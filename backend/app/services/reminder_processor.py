import logging
from datetime import datetime, timedelta, timezone
from typing import TypeAlias
from uuid import UUID

from sqlalchemy import String, literal, select, union_all
from sqlalchemy.orm import Session

from app.models.enums import EventStatus, NotificationType
from app.models.event import Event, EventReminder
from app.models.invitation import Invitation
from app.models.rsvp import RSVP, UserEventReminder
from app.services.notifications import create_notification
from app.services.reminders import _is_eligible_attendee

logger = logging.getLogger(__name__)
_DEFAULT_MAX_ATTEMPTS = 5
_DEFAULT_BATCH_SIZE = 100
ReminderModel: TypeAlias = type[EventReminder] | type[UserEventReminder]


def process_due_reminders(
    db: Session,
    *,
    now: datetime | None = None,
    limit: int = _DEFAULT_BATCH_SIZE,
    max_attempts: int = _DEFAULT_MAX_ATTEMPTS,
) -> dict[str, int]:
    """Deliver due reminders as in-app notifications in one database transaction."""
    if limit < 1:
        raise ValueError("limit must be positive.")
    if max_attempts < 1:
        raise ValueError("max_attempts must be positive.")

    processed_at = _utc_datetime(now or datetime.now(timezone.utc))
    result = {"processed": 0, "delivered": 0, "failed": 0, "cancelled": 0}
    stale_candidates = db.execute(
        _stale_reminder_candidates(processed_at, limit)
    ).all()
    result["cancelled"] += _lock_and_cancel_stale_reminders(
        db,
        EventReminder,
        [
            candidate.id
            for candidate in stale_candidates
            if candidate.kind == "event"
        ],
        processed_at,
    )
    result["cancelled"] += _lock_and_cancel_stale_reminders(
        db,
        UserEventReminder,
        [
            candidate.id
            for candidate in stale_candidates
            if candidate.kind == "personal"
        ],
        processed_at,
    )

    remaining = limit - result["cancelled"]
    candidates = (
        db.execute(
            _due_reminder_candidates(processed_at, remaining, max_attempts)
        ).all()
        if remaining
        else []
    )
    event_ids = [candidate.id for candidate in candidates if candidate.kind == "event"]
    personal_ids = [
        candidate.id for candidate in candidates if candidate.kind == "personal"
    ]
    event_reminders = _lock_due_reminders(
        db, EventReminder, event_ids, processed_at, max_attempts
    )
    user_reminders = _lock_due_reminders(
        db, UserEventReminder, personal_ids, processed_at, max_attempts
    )

    due_reminders = [
        (reminder.remind_at, reminder.id, reminder, event, False)
        for reminder, event in event_reminders
    ]
    due_reminders.extend(
        (reminder.remind_at, reminder.id, reminder, event, True)
        for reminder, event in user_reminders
    )
    due_reminders.sort(key=lambda item: (item[0], item[1]))

    for _, _, reminder, event, is_personal in due_reminders[:limit]:
        result["processed"] += 1
        delivered = (
            _deliver_personal_reminder(
                db, reminder, event, processed_at, max_attempts
            )
            if is_personal
            else _deliver_event_reminder(
                db, reminder, event, processed_at, max_attempts
            )
        )
        if delivered is True:
            result["delivered"] += 1
        elif delivered is False:
            result["failed"] += 1
        else:
            result["cancelled"] += 1

    db.commit()
    return result


def _deliver_event_reminder(
    db: Session,
    reminder: EventReminder,
    event: Event,
    now: datetime,
    max_attempts: int,
) -> bool:
    try:
        with db.begin_nested():
            recipient_ids = _event_recipient_ids(db, event.id, now)
            for user_id in recipient_ids:
                create_notification(
                    db,
                    user_id=user_id,
                    event_id=event.id,
                    notification_type=NotificationType.REMINDER,
                    title=f"Reminder: {event.title}",
                    body=f"{event.title} is coming up.",
                    idempotency_key=f"event-reminder:{reminder.id}:{user_id}",
                    sent_at=now,
                )
            reminder.sent_at = now
            reminder.attempts += 1
            reminder.next_attempt_at = None
            reminder.last_error = None
            db.flush()
    except Exception as exc:
        _record_failure(db, reminder, exc, now, max_attempts)
        return False
    return True


def _deliver_personal_reminder(
    db: Session,
    reminder: UserEventReminder,
    event: Event,
    now: datetime,
    max_attempts: int,
) -> bool | None:
    if not _is_eligible_attendee(db, event.id, reminder.user_id, now):
        reminder.cancelled_at = now
        reminder.next_attempt_at = None
        db.flush()
        return None

    try:
        with db.begin_nested():
            create_notification(
                db,
                user_id=reminder.user_id,
                event_id=event.id,
                notification_type=NotificationType.REMINDER,
                title=f"Reminder: {event.title}",
                body=f"{event.title} is coming up.",
                idempotency_key=f"user-event-reminder:{reminder.id}:{reminder.user_id}",
                sent_at=now,
            )
            reminder.sent_at = now
            reminder.attempts += 1
            reminder.next_attempt_at = None
            reminder.last_error = None
            db.flush()
    except Exception as exc:
        _record_failure(db, reminder, exc, now, max_attempts)
        return False
    return True


def _record_failure(
    db: Session,
    reminder: EventReminder | UserEventReminder,
    exc: Exception,
    now: datetime,
    max_attempts: int,
) -> None:
    reminder.attempts += 1
    reminder.last_error = str(exc)[:1000] or type(exc).__name__
    if reminder.attempts < max_attempts:
        retry_seconds = min(60 * (2 ** (reminder.attempts - 1)), 3_600)
        reminder.next_attempt_at = now + timedelta(seconds=retry_seconds)
    else:
        reminder.next_attempt_at = None
    logger.exception("Reminder %s delivery failed.", reminder.id)
    db.flush()


def _event_recipient_ids(db: Session, event_id: UUID, now: datetime) -> set[UUID]:
    invitation_user_ids = db.scalars(
        select(Invitation.invitee_user_id).where(
            Invitation.event_id == event_id,
            Invitation.invitee_user_id.is_not(None),
            Invitation.revoked_at.is_(None),
            (Invitation.expires_at.is_(None) | (Invitation.expires_at > now)),
        )
    ).all()
    rsvp_user_ids = db.scalars(
        select(RSVP.user_id).where(
            RSVP.event_id == event_id,
            RSVP.user_id.is_not(None),
        )
    ).all()
    candidate_ids = set(invitation_user_ids) | set(rsvp_user_ids)
    return {
        user_id
        for user_id in candidate_ids
        if _is_eligible_attendee(db, event_id, user_id, now)
    }


def _due_reminder_candidates(
    now: datetime,
    limit: int,
    max_attempts: int,
):
    event_candidates = (
        select(
            literal("event", type_=String()).label("kind"),
            EventReminder.id.label("id"),
            EventReminder.remind_at.label("remind_at"),
        )
        .join(Event, Event.id == EventReminder.event_id)
        .where(*_due_reminder_predicates(EventReminder, now, max_attempts))
    )
    personal_candidates = (
        select(
            literal("personal", type_=String()).label("kind"),
            UserEventReminder.id.label("id"),
            UserEventReminder.remind_at.label("remind_at"),
        )
        .join(Event, Event.id == UserEventReminder.event_id)
        .where(*_due_reminder_predicates(UserEventReminder, now, max_attempts))
    )
    return (
        union_all(event_candidates, personal_candidates)
        .order_by("remind_at", "id")
        .limit(limit)
    )


def _lock_due_reminders(
    db: Session,
    reminder_model: ReminderModel,
    reminder_ids: list[UUID],
    now: datetime,
    max_attempts: int,
) -> list[tuple[EventReminder | UserEventReminder, Event]]:
    if not reminder_ids:
        return []
    statement = _locked_due_reminders_statement(
        reminder_model, reminder_ids, now, max_attempts
    )
    return list(db.execute(statement).all())


def _locked_due_reminders_statement(
    reminder_model: ReminderModel,
    reminder_ids: list[UUID],
    now: datetime,
    max_attempts: int,
):
    return (
        select(reminder_model, Event)
        .join(Event, Event.id == reminder_model.event_id)
        .where(
            reminder_model.id.in_(reminder_ids),
            *_due_reminder_predicates(reminder_model, now, max_attempts),
        )
        .order_by(reminder_model.remind_at, reminder_model.id)
        .with_for_update(skip_locked=True, of=(reminder_model, Event))
    )


def _due_reminder_predicates(
    reminder_model: ReminderModel, now: datetime, max_attempts: int
):
    return (
        reminder_model.sent_at.is_(None),
        reminder_model.cancelled_at.is_(None),
        reminder_model.remind_at <= now,
        Event.ends_at > now,
        Event.status == EventStatus.PUBLISHED,
        reminder_model.attempts < max_attempts,
        (
            reminder_model.next_attempt_at.is_(None)
            | (reminder_model.next_attempt_at <= now)
        ),
    )


def _stale_reminder_candidates(now: datetime, limit: int):
    event_candidates = (
        select(
            literal("event", type_=String()).label("kind"),
            EventReminder.id.label("id"),
            EventReminder.remind_at.label("remind_at"),
        )
        .join(Event, Event.id == EventReminder.event_id)
        .where(*_stale_reminder_predicates(EventReminder, now))
    )
    personal_candidates = (
        select(
            literal("personal", type_=String()).label("kind"),
            UserEventReminder.id.label("id"),
            UserEventReminder.remind_at.label("remind_at"),
        )
        .join(Event, Event.id == UserEventReminder.event_id)
        .where(*_stale_reminder_predicates(UserEventReminder, now))
    )
    return (
        union_all(event_candidates, personal_candidates)
        .order_by("remind_at", "id")
        .limit(limit)
    )


def _lock_and_cancel_stale_reminders(
    db: Session,
    reminder_model: ReminderModel,
    reminder_ids: list[UUID],
    now: datetime,
) -> int:
    if not reminder_ids:
        return 0
    stale = list(
        db.scalars(
            select(reminder_model)
            .join(Event, Event.id == reminder_model.event_id)
            .where(
                reminder_model.id.in_(reminder_ids),
                *_stale_reminder_predicates(reminder_model, now),
            )
            .order_by(reminder_model.remind_at, reminder_model.id)
            .with_for_update(skip_locked=True, of=(reminder_model, Event))
        ).all()
    )
    for reminder in stale:
        reminder.cancelled_at = now
    db.flush()
    return len(stale)


def _stale_reminder_predicates(reminder_model: ReminderModel, now: datetime):
    return (
        reminder_model.sent_at.is_(None),
        reminder_model.cancelled_at.is_(None),
        (Event.status == EventStatus.CANCELLED) | (Event.ends_at <= now),
    )


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
