from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import NotificationChannel, NotificationType
from app.models.event import Event, EventCollaborator
from app.models.invitation import Invitation
from app.models.notification import Notification
from app.models.rsvp import RSVP
from app.models.user import User


def create_notification(
    db: Session,
    *,
    user_id: UUID,
    event_id: UUID | None,
    notification_type: NotificationType,
    title: str,
    body: str,
    idempotency_key: str,
    sent_at: datetime | None = None,
) -> Notification:
    existing = db.scalar(
        select(Notification).where(
            Notification.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        return existing

    try:
        with db.begin_nested():
            notification = Notification(
                user_id=user_id,
                event_id=event_id,
                channel=NotificationChannel.IN_APP,
                notification_type=notification_type,
                title=title[:200],
                body=body,
                idempotency_key=idempotency_key,
                sent_at=sent_at,
            )
            db.add(notification)
            db.flush()
    except IntegrityError as exc:
        if not _is_duplicate_idempotency_key(exc):
            raise
        existing = db.scalar(
            select(Notification).where(
                Notification.idempotency_key == idempotency_key
            )
        )
        if existing is None:
            raise
        return existing
    return notification


def _is_duplicate_idempotency_key(exc: IntegrityError) -> bool:
    diagnostic = getattr(exc.orig, "diag", None)
    if getattr(diagnostic, "constraint_name", None) == (
        "uq_notifications_idempotency_key"
    ):
        return True
    return str(exc.orig) == (
        "UNIQUE constraint failed: notifications.idempotency_key"
    )


def notify_event_audience(
    db: Session,
    event: Event,
    *,
    actor_user_id: UUID | None,
    notification_type: NotificationType,
    title: str,
    body: str,
    idempotency_key: str,
) -> None:
    now = datetime.now(timezone.utc)
    invitee_ids = db.scalars(
        select(Invitation.invitee_user_id).where(
            Invitation.event_id == event.id,
            Invitation.invitee_user_id.is_not(None),
            Invitation.revoked_at.is_(None),
            (Invitation.expires_at.is_(None) | (Invitation.expires_at > now)),
        )
    ).all()
    rsvp_user_ids = db.scalars(
        select(RSVP.user_id).where(
            RSVP.event_id == event.id,
            RSVP.user_id.is_not(None),
        )
    ).all()
    recipient_ids = set(invitee_ids) | set(rsvp_user_ids)
    if actor_user_id is not None:
        recipient_ids.discard(actor_user_id)
    if not recipient_ids:
        return

    active_recipient_ids = set(
        db.scalars(
            select(User.id).where(
                User.id.in_(recipient_ids),
                User.is_active.is_(True),
            )
        ).all()
    )
    for recipient_id in active_recipient_ids:
        create_notification(
            db,
            user_id=recipient_id,
            event_id=event.id,
            notification_type=notification_type,
            title=title,
            body=body,
            idempotency_key=f"{idempotency_key}:{recipient_id}",
        )


def notify_event_managers(
    db: Session,
    event: Event,
    *,
    actor_user_id: UUID | None,
    notification_type: NotificationType,
    title: str,
    body: str,
    idempotency_key: str,
) -> None:
    recipient_ids = {event.owner_id}
    recipient_ids.update(
        db.scalars(
            select(EventCollaborator.user_id).where(
                EventCollaborator.event_id == event.id
            )
        ).all()
    )
    if actor_user_id is not None:
        recipient_ids.discard(actor_user_id)
    if not recipient_ids:
        return

    for recipient_id in db.scalars(
        select(User.id).where(
            User.id.in_(recipient_ids),
            User.is_active.is_(True),
        )
    ).all():
        create_notification(
            db,
            user_id=recipient_id,
            event_id=event.id,
            notification_type=notification_type,
            title=title,
            body=body,
            idempotency_key=f"{idempotency_key}:{recipient_id}",
        )
