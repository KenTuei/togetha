from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.events import EventRead
from app.schemas.invitations import (
    GuestRSVPUpdateRequest,
    InvitationCreate,
    InvitationCreatedRead,
    InvitationRSVPRequest,
    RSVPRead,
    RegisteredRSVPRequest,
    ShareLinkCreate,
    ShareLinkCreatedRead,
    ShareLinkRSVPRequest,
    TokenLookup,
)
from app.services.events import (
    EventConflictError,
    EventNotFoundError,
    UserNotFoundError,
)
from app.services.invitations import (
    CreatedInvitation,
    CreatedShareLink,
    DuplicateInvitationError,
    EventFullError,
    InvalidAccessTokenError,
    InvalidExpiryError,
    RSVPResult,
    create_invitation,
    create_share_link,
    disable_share_link,
    get_invitation_event,
    get_share_link_event,
    respond_as_registered_user,
    respond_to_invitation,
    respond_to_share_link,
    revoke_invitation,
    update_guest_rsvp,
)

router = APIRouter(tags=["invitations", "rsvps"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="The event, invitation, or link was not found.",
    )


def _conflict(message: str = "The event or invitation cannot be changed.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)


def _invalid_token() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="The invitation or link is invalid.",
    )


def _rsvp_response(result: RSVPResult) -> RSVPRead:
    response = RSVPRead.model_validate(result.rsvp)
    return response.model_copy(
        update={"guest_access_token": result.guest_access_token}
    )


def _invitation_response(result: CreatedInvitation) -> InvitationCreatedRead:
    invitation = result.invitation
    return InvitationCreatedRead(
        id=invitation.id,
        event_id=invitation.event_id,
        invitee_user_id=invitation.invitee_user_id,
        guest_name=invitation.invitee_name,
        guest_email=invitation.invitee_email,
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
        token=result.token,
    )


def _share_link_response(result: CreatedShareLink) -> ShareLinkCreatedRead:
    share_link = result.share_link
    return ShareLinkCreatedRead(
        id=share_link.id,
        event_id=share_link.event_id,
        expires_at=share_link.expires_at,
        disabled_at=share_link.disabled_at,
        created_at=share_link.created_at,
        token=result.token,
    )


@router.post(
    "/events/{event_id}/invitations",
    response_model=InvitationCreatedRead,
    status_code=status.HTTP_201_CREATED,
)
def create_event_invitation(
    event_id: UUID,
    request: InvitationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> InvitationCreatedRead:
    try:
        return _invitation_response(
            create_invitation(db, event_id, current_user, request)
        )
    except EventNotFoundError:
        raise _not_found() from None
    except UserNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invitee not found."
        ) from None
    except (EventConflictError, DuplicateInvitationError):
        raise _conflict("An active invitation already exists or the event is unavailable.") from None
    except InvalidExpiryError:
        raise HTTPException(
            status_code=422, detail="Invitation expiration must be in the future."
        ) from None


@router.delete(
    "/events/{event_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def revoke_event_invitation(
    event_id: UUID,
    invitation_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    try:
        revoke_invitation(db, event_id, invitation_id, current_user.id)
    except EventNotFoundError:
        raise _not_found() from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invitations/access", response_model=EventRead)
def invitation_access(
    request: TokenLookup, db: Session = Depends(get_db)
) -> EventRead:
    try:
        return get_invitation_event(db, request.token)
    except InvalidAccessTokenError:
        raise _invalid_token() from None


@router.post("/invitations/respond", response_model=RSVPRead)
def invitation_rsvp(
    request: InvitationRSVPRequest, db: Session = Depends(get_db)
) -> RSVPRead:
    try:
        return _rsvp_response(
            respond_to_invitation(db, request.token, request.status)
        )
    except InvalidAccessTokenError:
        raise _invalid_token() from None
    except EventFullError:
        raise _conflict("The event is full.") from None


@router.post(
    "/events/{event_id}/share-links",
    response_model=ShareLinkCreatedRead,
    status_code=status.HTTP_201_CREATED,
)
def create_event_share_link(
    event_id: UUID,
    request: ShareLinkCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ShareLinkCreatedRead:
    try:
        return _share_link_response(
            create_share_link(db, event_id, current_user, request)
        )
    except EventNotFoundError:
        raise _not_found() from None
    except EventConflictError:
        raise _conflict(
            "Share links require an available LINK_ONLY event."
        ) from None
    except InvalidExpiryError:
        raise HTTPException(
            status_code=422, detail="Share-link expiration must be in the future."
        ) from None


@router.delete(
    "/events/{event_id}/share-links/{share_link_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def disable_event_share_link(
    event_id: UUID,
    share_link_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    try:
        disable_share_link(db, event_id, share_link_id, current_user.id)
    except EventNotFoundError:
        raise _not_found() from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/share-links/access", response_model=EventRead)
def share_link_access(
    request: TokenLookup, db: Session = Depends(get_db)
) -> EventRead:
    try:
        return get_share_link_event(db, request.token)
    except InvalidAccessTokenError:
        raise _invalid_token() from None


@router.post("/share-links/respond", response_model=RSVPRead)
def share_link_rsvp(
    request: ShareLinkRSVPRequest,
    db: Session = Depends(get_db),
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        max_length=100,
    ),
) -> RSVPRead:
    try:
        return _rsvp_response(
            respond_to_share_link(
                db,
                request.token,
                request.status,
                request.guest_name,
                str(request.guest_email) if request.guest_email else None,
                (
                    idempotency_key.strip()
                    if idempotency_key and idempotency_key.strip()
                    else None
                ),
            )
        )
    except InvalidAccessTokenError:
        raise _invalid_token() from None
    except EventFullError:
        raise _conflict("The event is full.") from None


@router.put("/events/{event_id}/rsvp", response_model=RSVPRead)
def registered_user_rsvp(
    event_id: UUID,
    request: RegisteredRSVPRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> RSVPRead:
    try:
        return _rsvp_response(
            respond_as_registered_user(
                db, event_id, current_user.id, request.status
            )
        )
    except InvalidAccessTokenError:
        raise _invalid_token() from None
    except EventFullError:
        raise _conflict("The event is full.") from None


@router.put("/guest-rsvps/respond", response_model=RSVPRead)
def guest_rsvp_update(
    request: GuestRSVPUpdateRequest, db: Session = Depends(get_db)
) -> RSVPRead:
    try:
        return _rsvp_response(
            update_guest_rsvp(db, request.token, request.status)
        )
    except InvalidAccessTokenError:
        raise _invalid_token() from None
    except EventFullError:
        raise _conflict("The event is full.") from None
