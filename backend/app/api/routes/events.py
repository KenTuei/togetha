from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.events import (
    CollaboratorRead,
    EventCreate,
    EventRead,
    EventRSVPRead,
    EventUpdate,
)
from app.services.events import (
    EventConflictError,
    EventNotFoundError,
    EventValidationError,
    UserNotFoundError,
    add_collaborator,
    cancel_event,
    create_event,
    get_event,
    list_user_events,
    list_event_rsvps,
    publish_event,
    remove_collaborator,
    update_event,
)

router = APIRouter(prefix="/events", tags=["events"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Event not found."
    )


def _conflict() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="The event cannot be changed in its current state.",
    )


@router.post("", response_model=EventRead, status_code=status.HTTP_201_CREATED)
def create(
    request: EventCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EventRead:
    return create_event(db, current_user, request)


@router.get("", response_model=list[EventRead])
def list_events(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[EventRead]:
    return list_user_events(db, current_user.id)


@router.get("/{event_id}", response_model=EventRead)
def read_event(
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EventRead:
    try:
        return get_event(db, event_id, current_user.id)
    except EventNotFoundError:
        raise _not_found() from None


@router.get("/{event_id}/rsvps", response_model=list[EventRSVPRead])
def list_rsvps(
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[EventRSVPRead]:
    try:
        return list_event_rsvps(db, event_id, current_user.id)
    except EventNotFoundError:
        raise _not_found() from None


@router.patch("/{event_id}", response_model=EventRead)
def patch_event(
    event_id: UUID,
    request: EventUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EventRead:
    try:
        return update_event(db, event_id, current_user.id, request)
    except EventNotFoundError:
        raise _not_found() from None
    except EventConflictError:
        raise _conflict() from None
    except EventValidationError:
        raise HTTPException(
            status_code=422,
            detail="Event end must be later than its start.",
        ) from None


@router.post("/{event_id}/publish", response_model=EventRead)
def publish(
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EventRead:
    try:
        return publish_event(db, event_id, current_user.id)
    except EventNotFoundError:
        raise _not_found() from None
    except EventConflictError:
        raise _conflict() from None


@router.post("/{event_id}/cancel", response_model=EventRead)
def cancel(
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EventRead:
    try:
        return cancel_event(db, event_id, current_user.id)
    except EventNotFoundError:
        raise _not_found() from None
    except EventConflictError:
        raise _conflict() from None


@router.put(
    "/{event_id}/collaborators/{collaborator_id}",
    response_model=CollaboratorRead,
)
def appoint_collaborator(
    event_id: UUID,
    collaborator_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CollaboratorRead:
    try:
        collaborator = add_collaborator(
            db, event_id, current_user.id, collaborator_id
        )
    except EventNotFoundError:
        raise _not_found() from None
    except EventConflictError:
        raise _conflict() from None
    except UserNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found."
        ) from None
    return CollaboratorRead(
        user_id=collaborator.id, display_name=collaborator.display_name
    )


@router.delete(
    "/{event_id}/collaborators/{collaborator_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def unappoint_collaborator(
    event_id: UUID,
    collaborator_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    try:
        remove_collaborator(db, event_id, current_user.id, collaborator_id)
    except EventNotFoundError:
        raise _not_found() from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
