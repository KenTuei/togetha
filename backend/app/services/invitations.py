from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import generate_secure_token, hash_secure_token
from app.models.enums import (
    EventStatus,
    EventVisibility,
    NotificationType,
    RSVPStatus,
)
from app.models.event import Event
from app.models.invitation import EventShareLink, Invitation
from app.models.rsvp import RSVP
from app.models.user import User
from app.schemas.auth import normalize_email_address
from app.schemas.invitations import (
    InvitationCreate,
    RSVPChoice,
    ShareLinkCreate,
)
from app.services.events import (
    EventConflictError,
    EventNotFoundError,
    UserNotFoundError,
    _event_for_user,
)
from app.services.notifications import create_notification, notify_event_managers
from app.services.reminders import cancel_personal_reminders_if_ineligible

_DEFAULT_LINK_LIFETIME = timedelta(days=30)


class InvalidAccessTokenError(Exception):
    pass


class DuplicateInvitationError(Exception):
    pass


class InvalidExpiryError(Exception):
    pass


class EventFullError(Exception):
    pass


@dataclass(frozen=True)
class CreatedInvitation:
    invitation: Invitation
    token: str


@dataclass(frozen=True)
class CreatedShareLink:
    share_link: EventShareLink
    token: str


@dataclass(frozen=True)
class RSVPResult:
    rsvp: RSVP
    guest_access_token: str | None


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _expiry(requested: datetime | None) -> datetime:
    now = datetime.now(timezone.utc)
    expires_at = _utc_datetime(requested) if requested is not None else (
        now + _DEFAULT_LINK_LIFETIME
    )
    if expires_at <= now:
        raise InvalidExpiryError
    return expires_at


def _is_expired(expires_at: datetime | None) -> bool:
    return expires_at is not None and _utc_datetime(expires_at) <= datetime.now(
        timezone.utc
    )


def _guest_identity(name: str | None, email: str | None) -> tuple[str, str | None]:
    return (
        (name or "").strip().casefold(),
        normalize_email_address(email) if email else None,
    )


def _ensure_event_can_receive_rsvps(event: Event) -> None:
    if event.status != EventStatus.PUBLISHED:
        raise InvalidAccessTokenError


def _lock_event(db: Session, event_id: UUID) -> Event:
    event = db.scalar(
        select(Event).where(Event.id == event_id).with_for_update(of=Event)
    )
    if event is None:
        raise InvalidAccessTokenError
    _ensure_event_can_receive_rsvps(event)
    return event


def create_invitation(
    db: Session, event_id: UUID, inviter: User, request: InvitationCreate
) -> CreatedInvitation:
    event = _event_for_user(db, event_id, inviter.id, for_update=True)
    if event.status == EventStatus.CANCELLED:
        raise EventConflictError

    now = datetime.now(timezone.utc)
    expires_at = _expiry(request.expires_at)
    if request.invitee_user_id is not None:
        invitee = db.get(User, request.invitee_user_id)
        if invitee is None or not invitee.is_active:
            raise UserNotFoundError
        existing_invitations = list(
            db.scalars(
                select(Invitation).where(
                    Invitation.event_id == event.id,
                    Invitation.invitee_user_id == invitee.id,
                    Invitation.revoked_at.is_(None),
                )
            ).all()
        )
        for existing in existing_invitations:
            if not _is_expired(existing.expires_at):
                raise DuplicateInvitationError
            existing.revoked_at = now
        invitee_user_id = invitee.id
        guest_name = guest_email = None
    else:
        invitee_user_id = None
        guest_name = request.guest_name
        guest_email = (
            normalize_email_address(str(request.guest_email))
            if request.guest_email is not None
            else None
        )
        identity = _guest_identity(guest_name, guest_email)
        existing_invitations = list(
            db.scalars(
                select(Invitation).where(
                    Invitation.event_id == event.id,
                    Invitation.invitee_user_id.is_(None),
                    Invitation.revoked_at.is_(None),
                )
            ).all()
        )
        for existing in existing_invitations:
            if _is_expired(existing.expires_at):
                existing.revoked_at = now
            elif _guest_identity(
                existing.invitee_name, existing.invitee_email
            ) == identity:
                raise DuplicateInvitationError

    token = generate_secure_token()
    invitation = Invitation(
        event_id=event.id,
        inviter_id=inviter.id,
        invitee_user_id=invitee_user_id,
        invitee_name=guest_name,
        invitee_email=guest_email,
        token_hash=hash_secure_token(token),
        expires_at=expires_at,
    )
    db.add(invitation)
    db.flush()
    if invitee_user_id is not None and invitee_user_id != inviter.id:
        create_notification(
            db,
            user_id=invitee_user_id,
            event_id=event.id,
            notification_type=NotificationType.INVITATION,
            title=f"You're invited to {event.title}",
            body=f"{inviter.display_name} invited you to an event.",
            idempotency_key=f"invitation-received:{invitation.id}",
        )
    db.commit()
    db.refresh(invitation)
    return CreatedInvitation(invitation=invitation, token=token)


def revoke_invitation(
    db: Session, event_id: UUID, invitation_id: UUID, user_id: UUID
) -> None:
    event = _event_for_user(db, event_id, user_id, for_update=True)
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.id == invitation_id, Invitation.event_id == event.id
        )
    )
    if invitation is None:
        raise EventNotFoundError
    if invitation.revoked_at is None:
        invitation.revoked_at = datetime.now(timezone.utc)
        rsvp = db.scalar(
            select(RSVP).where(RSVP.invitation_id == invitation.id)
        )
        if rsvp is not None and rsvp.user_id is None:
            rsvp.access_token_hash = hash_secure_token(generate_secure_token())
        if invitation.invitee_user_id is not None:
            cancel_personal_reminders_if_ineligible(
                db,
                event.id,
                invitation.invitee_user_id,
                now=invitation.revoked_at,
            )
        db.commit()


def create_share_link(
    db: Session, event_id: UUID, creator: User, request: ShareLinkCreate
) -> CreatedShareLink:
    event = _event_for_user(db, event_id, creator.id, for_update=True)
    if event.status == EventStatus.CANCELLED:
        raise EventConflictError
    if event.visibility != EventVisibility.LINK_ONLY:
        raise EventConflictError

    token = generate_secure_token()
    share_link = EventShareLink(
        event_id=event.id,
        created_by_user_id=creator.id,
        token_hash=hash_secure_token(token),
        expires_at=_expiry(request.expires_at),
    )
    db.add(share_link)
    db.commit()
    db.refresh(share_link)
    return CreatedShareLink(share_link=share_link, token=token)


def disable_share_link(
    db: Session, event_id: UUID, share_link_id: UUID, user_id: UUID
) -> None:
    event = _event_for_user(db, event_id, user_id, for_update=True)
    share_link = db.scalar(
        select(EventShareLink).where(
            EventShareLink.id == share_link_id,
            EventShareLink.event_id == event.id,
        )
    )
    if share_link is None:
        raise EventNotFoundError
    if share_link.disabled_at is None:
        share_link.disabled_at = datetime.now(timezone.utc)
        db.commit()


def _active_invitation(db: Session, token: str) -> Invitation:
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.token_hash == hash_secure_token(token)
        )
    )
    if (
        invitation is None
        or invitation.revoked_at is not None
        or _is_expired(invitation.expires_at)
    ):
        raise InvalidAccessTokenError
    return invitation


def _active_share_link(db: Session, token: str) -> EventShareLink:
    share_link = db.scalar(
        select(EventShareLink).where(
            EventShareLink.token_hash == hash_secure_token(token)
        )
    )
    if (
        share_link is None
        or share_link.disabled_at is not None
        or _is_expired(share_link.expires_at)
    ):
        raise InvalidAccessTokenError
    return share_link


def get_invitation_event(db: Session, token: str) -> Event:
    invitation = _active_invitation(db, token)
    event = db.get(Event, invitation.event_id)
    if event is None or event.status != EventStatus.PUBLISHED:
        raise InvalidAccessTokenError
    return event


def get_share_link_event(db: Session, token: str) -> Event:
    share_link = _active_share_link(db, token)
    event = db.get(Event, share_link.event_id)
    if (
        event is None
        or event.visibility != EventVisibility.LINK_ONLY
        or event.status != EventStatus.PUBLISHED
    ):
        raise InvalidAccessTokenError
    return event


def _rsvp_status(choice: RSVPChoice) -> RSVPStatus:
    if choice == RSVPChoice.DECLINED:
        return RSVPStatus.CANT_MAKE_IT
    return RSVPStatus(choice.value)


def _ensure_capacity(
    db: Session, event: Event, current_rsvp: RSVP | None, status: RSVPStatus
) -> None:
    current_is_counted = (
        current_rsvp is not None and current_rsvp.status == RSVPStatus.GOING
    )
    if current_is_counted and current_rsvp.invitation_id is not None:
        invitation_revoked_at = db.scalar(
            select(Invitation.revoked_at).where(
                Invitation.id == current_rsvp.invitation_id
            )
        )
        current_is_counted = invitation_revoked_at is None
    if status != RSVPStatus.GOING or current_is_counted:
        return
    confirmed_count = db.scalar(
        select(func.count())
        .select_from(RSVP)
        .outerjoin(Invitation, Invitation.id == RSVP.invitation_id)
        .where(
            RSVP.event_id == event.id,
            RSVP.status == RSVPStatus.GOING,
            (RSVP.invitation_id.is_(None) | Invitation.revoked_at.is_(None)),
        )
    )
    if event.capacity is not None and confirmed_count >= event.capacity:
        raise EventFullError


def _save_rsvp(
    db: Session,
    event: Event,
    status: RSVPStatus,
    *,
    invitation: Invitation | None = None,
    user_id: UUID | None = None,
    guest_name: str | None = None,
    guest_email: str | None = None,
    notification_idempotency_key: str | None = None,
) -> RSVPResult:
    rsvp = None
    if user_id is not None:
        rsvp = db.scalar(
            select(RSVP).where(
                RSVP.event_id == event.id,
                RSVP.user_id == user_id,
            )
        )
    elif invitation is not None:
        rsvp = db.scalar(
            select(RSVP).where(
                RSVP.event_id == event.id,
                RSVP.invitation_id == invitation.id,
            )
        )

    previous_status = rsvp.status if rsvp is not None else None
    is_new_rsvp = rsvp is None
    try:
        _ensure_capacity(db, event, rsvp, status)
        now = datetime.now(timezone.utc)
        guest_access_token = None
        if rsvp is None:
            if user_id is None:
                guest_access_token = generate_secure_token()
            rsvp = RSVP(
                event_id=event.id,
                invitation_id=invitation.id if invitation is not None else None,
                user_id=user_id,
                guest_name=guest_name if user_id is None else None,
                guest_email=guest_email if user_id is None else None,
                access_token_hash=(
                    hash_secure_token(guest_access_token)
                    if guest_access_token is not None
                    else None
                ),
                status=status,
                responded_at=now,
            )
            db.add(rsvp)
        else:
            if invitation is not None:
                rsvp.invitation_id = invitation.id
            rsvp.user_id = user_id
            rsvp.guest_name = guest_name if user_id is None else None
            rsvp.guest_email = guest_email if user_id is None else None
            if user_id is not None:
                rsvp.access_token_hash = None
            elif rsvp.access_token_hash is None:
                guest_access_token = generate_secure_token()
                rsvp.access_token_hash = hash_secure_token(guest_access_token)
            rsvp.status = status
            rsvp.responded_at = now

        db.flush()
        if user_id is not None and status == RSVPStatus.CANT_MAKE_IT:
            cancel_personal_reminders_if_ineligible(
                db,
                event.id,
                user_id,
                now=now,
            )
        if previous_status != status:
            action = "received" if is_new_rsvp else "updated"
            notify_event_managers(
                db,
                event,
                actor_user_id=user_id,
                notification_type=NotificationType.RSVP_UPDATE,
                title=f"RSVP {action}: {event.title}",
                body=(
                    f"{guest_name or 'A guest'} responded {status.value}."
                    if user_id is None
                    else f"A registered attendee responded {status.value}."
                ),
                idempotency_key=(
                    f"{notification_idempotency_key}:{action}"
                    if notification_idempotency_key is not None
                    else f"rsvp-{action}:{rsvp.id}:{uuid4()}"
                ),
            )
        db.commit()
        db.refresh(rsvp)
    except Exception:
        db.rollback()
        raise
    return RSVPResult(rsvp=rsvp, guest_access_token=guest_access_token)


def respond_to_invitation(
    db: Session, token: str, choice: RSVPChoice
) -> RSVPResult:
    invitation = _active_invitation(db, token)
    event = _lock_event(db, invitation.event_id)
    invitation = _active_invitation(db, token)
    if invitation.event_id != event.id:
        raise InvalidAccessTokenError
    return _save_rsvp(
        db,
        event,
        _rsvp_status(choice),
        invitation=invitation,
        user_id=invitation.invitee_user_id,
        guest_name=invitation.invitee_name,
        guest_email=invitation.invitee_email,
    )


def respond_to_share_link(
    db: Session,
    token: str,
    choice: RSVPChoice,
    guest_name: str,
    guest_email: str | None,
    notification_idempotency_key: str | None = None,
) -> RSVPResult:
    share_link = _active_share_link(db, token)
    event = _lock_event(db, share_link.event_id)
    share_link = _active_share_link(db, token)
    if (
        share_link.event_id != event.id
        or event.visibility != EventVisibility.LINK_ONLY
    ):
        raise InvalidAccessTokenError
    return _save_rsvp(
        db,
        event,
        _rsvp_status(choice),
        guest_name=guest_name,
        guest_email=guest_email,
        notification_idempotency_key=(
            f"share-link-rsvp:{event.id}:{notification_idempotency_key}"
            if notification_idempotency_key is not None
            else None
        ),
    )


def respond_as_registered_user(
    db: Session, event_id: UUID, user_id: UUID, choice: RSVPChoice
) -> RSVPResult:
    event = _lock_event(db, event_id)
    invitation = db.scalar(
        select(Invitation)
        .where(
            Invitation.event_id == event.id,
            Invitation.invitee_user_id == user_id,
            Invitation.revoked_at.is_(None),
        )
        .order_by(Invitation.created_at.desc())
    )
    if invitation is None or _is_expired(invitation.expires_at):
        raise InvalidAccessTokenError
    return _save_rsvp(
        db,
        event,
        _rsvp_status(choice),
        invitation=invitation,
        user_id=user_id,
    )


def update_guest_rsvp(
    db: Session, token: str, choice: RSVPChoice
) -> RSVPResult:
    token_hash = hash_secure_token(token)
    rsvp = db.scalar(
        select(RSVP).where(
            RSVP.access_token_hash == token_hash,
            RSVP.user_id.is_(None),
        )
    )
    if rsvp is None:
        raise InvalidAccessTokenError
    event = _lock_event(db, rsvp.event_id)
    rsvp = db.scalar(
        select(RSVP).where(
            RSVP.id == rsvp.id,
            RSVP.access_token_hash == token_hash,
            RSVP.user_id.is_(None),
        )
    )
    if rsvp is None:
        raise InvalidAccessTokenError
    try:
        _ensure_capacity(db, event, rsvp, _rsvp_status(choice))
        previous_status = rsvp.status
        rsvp.status = _rsvp_status(choice)
        rsvp.responded_at = datetime.now(timezone.utc)
        if previous_status != rsvp.status:
            notify_event_managers(
                db,
                event,
                actor_user_id=None,
                notification_type=NotificationType.RSVP_UPDATE,
                title=f"RSVP updated: {event.title}",
                body=f"{rsvp.guest_name or 'A guest'} changed their RSVP to {rsvp.status.value}.",
                idempotency_key=f"rsvp-status-changed:{rsvp.id}:{uuid4()}",
            )
        db.commit()
        db.refresh(rsvp)
    except Exception:
        db.rollback()
        raise
    return RSVPResult(rsvp=rsvp, guest_access_token=None)
