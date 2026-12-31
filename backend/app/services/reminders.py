from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import EventStatus, RSVPStatus
from app.models.event import Event, EventReminder
from app.models.invitation import Invitation
from app.models.rsvp import RSVP, UserEventReminder
from app.models.user import User
from app.schemas.reminders import (
    EventReminderCreate,
    EventReminderUpdate,
    PersonalReminderCreate,
    PersonalReminderUpdate,
)
from app.services.events import EventNotFoundError, _event_for_user


class ReminderConflictError(Exception):
    pass


class ReminderNotFoundError(Exception):
    pass


class ReminderValidationError(Exception):
    pass


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _validate_event_available(event: Event, now: datetime) -> None:
    if event.status == EventStatus.CANCELLED:
        raise ReminderConflictError
    if _utc_datetime(event.ends_at) <= now:
        raise ReminderConflictError


def _event_remind_at(event: Event, minutes_before: int, now: datetime) -> datetime:
    remind_at = _utc_datetime(event.starts_at) - timedelta(minutes=minutes_before)
    if remind_at <= now:
        raise ReminderValidationError
    return remind_at


def _duplicate_event_reminder(
    db: Session, event_id: UUID, remind_at: datetime, excluding_id: UUID | None = None
) -> bool:
    statement = select(EventReminder.id).where(
        EventReminder.event_id == event_id,
        EventReminder.remind_at == remind_at,
    )
    if excluding_id is not None:
        statement = statement.where(EventReminder.id != excluding_id)
    return db.scalar(statement) is not None


def create_event_reminder(
    db: Session,
    event_id: UUID,
    user_id: UUID,
    request: EventReminderCreate,
) -> EventReminder:
    event = _event_for_user(db, event_id, user_id, for_update=True)
    now = datetime.now(timezone.utc)
    _validate_event_available(event, now)
    remind_at = _event_remind_at(event, request.minutes_before, now)
    if _duplicate_event_reminder(db, event.id, remind_at):
        raise ReminderConflictError

    reminder = EventReminder(
        event_id=event.id,
        created_by_user_id=user_id,
        remind_at=remind_at,
    )
    db.add(reminder)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_duplicate_event_time(exc):
            raise ReminderConflictError from None
        raise
    db.refresh(reminder)
    return reminder


def list_event_reminders(db: Session, event_id: UUID, user_id: UUID) -> list[EventReminder]:
    event = _event_for_user(db, event_id, user_id)
    return list(
        db.scalars(
            select(EventReminder)
            .where(EventReminder.event_id == event.id)
            .order_by(EventReminder.remind_at, EventReminder.id)
        ).all()
    )


def update_event_reminder(
    db: Session,
    event_id: UUID,
    reminder_id: UUID,
    user_id: UUID,
    request: EventReminderUpdate,
) -> EventReminder:
    event = _event_for_user(db, event_id, user_id, for_update=True)
    reminder = db.scalar(
        select(EventReminder)
        .where(
            EventReminder.id == reminder_id,
            EventReminder.event_id == event.id,
        )
        .with_for_update()
    )
    if reminder is None:
        raise ReminderNotFoundError
    if reminder.sent_at is not None or reminder.cancelled_at is not None:
        raise ReminderConflictError

    now = datetime.now(timezone.utc)
    _validate_event_available(event, now)
    remind_at = _event_remind_at(event, request.minutes_before, now)
    if _duplicate_event_reminder(db, event.id, remind_at, excluding_id=reminder.id):
        raise ReminderConflictError
    reminder.remind_at = remind_at
    reminder.attempts = 0
    reminder.next_attempt_at = None
    reminder.last_error = None
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_duplicate_event_time(exc):
            raise ReminderConflictError from None
        raise
    db.refresh(reminder)
    return reminder


def delete_event_reminder(
    db: Session, event_id: UUID, reminder_id: UUID, user_id: UUID
) -> None:
    event = _event_for_user(db, event_id, user_id, for_update=True)
    reminder = db.scalar(
        select(EventReminder)
        .where(
            EventReminder.id == reminder_id,
            EventReminder.event_id == event.id,
        )
        .with_for_update()
    )
    if reminder is None:
        raise ReminderNotFoundError
    db.delete(reminder)
    db.commit()


def _is_eligible_attendee(
    db: Session, event_id: UUID, user_id: UUID, now: datetime
) -> bool:
    active_user = db.scalar(
        select(User.id).where(User.id == user_id, User.is_active.is_(True))
    )
    if active_user is None:
        return False

    rsvp_status = db.scalar(
        select(RSVP.status).where(
            RSVP.event_id == event_id,
            RSVP.user_id == user_id,
        )
    )
    if rsvp_status == RSVPStatus.CANT_MAKE_IT:
        return False
    # An active invitation is required for RSVP and invitation-only attendees.
    # A previous GOING/MAYBE RSVP cannot outlive its invitation, and any decline
    # overrides all active invitations.
    active_invitation = db.scalar(
        select(Invitation.id).where(
            Invitation.event_id == event_id,
            Invitation.invitee_user_id == user_id,
            Invitation.revoked_at.is_(None),
            (Invitation.expires_at.is_(None) | (Invitation.expires_at > now)),
        )
    )
    return active_invitation is not None


def cancel_personal_reminders_if_ineligible(
    db: Session,
    event_id: UUID,
    user_id: UUID,
    *,
    now: datetime | None = None,
) -> int:
    checked_at = _utc_datetime(now or datetime.now(timezone.utc))
    if _is_eligible_attendee(db, event_id, user_id, checked_at):
        return 0
    result = db.execute(
        update(UserEventReminder)
        .where(
            UserEventReminder.event_id == event_id,
            UserEventReminder.user_id == user_id,
            UserEventReminder.sent_at.is_(None),
            UserEventReminder.cancelled_at.is_(None),
        )
        .values(cancelled_at=checked_at, next_attempt_at=None)
    )
    return result.rowcount or 0


def _personal_reminder_event(
    db: Session, event_id: UUID, *, for_update: bool = False
) -> Event:
    statement = select(Event).where(Event.id == event_id)
    if for_update:
        statement = statement.with_for_update(of=Event)
    event = db.scalar(statement)
    if event is None:
        raise EventNotFoundError
    _validate_event_available(event, datetime.now(timezone.utc))
    return event


def create_personal_reminder(
    db: Session,
    event_id: UUID,
    user_id: UUID,
    request: PersonalReminderCreate,
) -> UserEventReminder:
    event = _personal_reminder_event(db, event_id, for_update=True)
    now = datetime.now(timezone.utc)
    if not _is_eligible_attendee(db, event.id, user_id, now):
        raise EventNotFoundError

    remind_at = _utc_datetime(request.remind_at)
    if remind_at <= now or remind_at >= _utc_datetime(event.ends_at):
        raise ReminderValidationError
    existing = db.scalar(
        select(UserEventReminder.id).where(
            UserEventReminder.event_id == event.id,
            UserEventReminder.user_id == user_id,
            UserEventReminder.remind_at == remind_at,
        )
    )
    if existing is not None:
        raise ReminderConflictError

    reminder = UserEventReminder(
        event_id=event.id,
        user_id=user_id,
        remind_at=remind_at,
    )
    db.add(reminder)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_duplicate_personal_time(exc):
            raise ReminderConflictError from None
        raise
    db.refresh(reminder)
    return reminder


def list_personal_reminders(
    db: Session, user_id: UUID, event_id: UUID | None = None
) -> list[UserEventReminder]:
    statement = select(UserEventReminder).where(
        UserEventReminder.user_id == user_id
    )
    if event_id is not None:
        event = _personal_reminder_event(db, event_id)
        now = datetime.now(timezone.utc)
        if not _is_eligible_attendee(db, event.id, user_id, now):
            raise EventNotFoundError
        statement = statement.where(UserEventReminder.event_id == event_id)
    return list(
        db.scalars(
            statement.order_by(UserEventReminder.remind_at, UserEventReminder.id)
        ).all()
    )


def update_personal_reminder(
    db: Session,
    reminder_id: UUID,
    user_id: UUID,
    request: PersonalReminderUpdate,
) -> UserEventReminder:
    reminder = db.scalar(
        select(UserEventReminder).where(
            UserEventReminder.id == reminder_id,
            UserEventReminder.user_id == user_id,
        )
    )
    if reminder is None:
        raise ReminderNotFoundError
    event = _personal_reminder_event(db, reminder.event_id, for_update=True)
    reminder = db.scalar(
        select(UserEventReminder)
        .where(
            UserEventReminder.id == reminder_id,
            UserEventReminder.user_id == user_id,
        )
        .with_for_update()
    )
    if reminder is None:
        raise ReminderNotFoundError
    if reminder.sent_at is not None or reminder.cancelled_at is not None:
        raise ReminderConflictError

    now = datetime.now(timezone.utc)
    if not _is_eligible_attendee(db, event.id, user_id, now):
        raise ReminderNotFoundError
    remind_at = _utc_datetime(request.remind_at)
    if remind_at <= now or remind_at >= _utc_datetime(event.ends_at):
        raise ReminderValidationError
    existing = db.scalar(
        select(UserEventReminder.id).where(
            UserEventReminder.event_id == event.id,
            UserEventReminder.user_id == user_id,
            UserEventReminder.remind_at == remind_at,
            UserEventReminder.id != reminder.id,
        )
    )
    if existing is not None:
        raise ReminderConflictError
    reminder.remind_at = remind_at
    reminder.attempts = 0
    reminder.next_attempt_at = None
    reminder.last_error = None
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if _is_duplicate_personal_time(exc):
            raise ReminderConflictError from None
        raise
    db.refresh(reminder)
    return reminder


def delete_personal_reminder(db: Session, reminder_id: UUID, user_id: UUID) -> None:
    reminder = db.scalar(
        select(UserEventReminder)
        .where(
            UserEventReminder.id == reminder_id,
            UserEventReminder.user_id == user_id,
        )
        .with_for_update()
    )
    if reminder is None:
        raise ReminderNotFoundError
    db.delete(reminder)
    db.commit()


def _is_duplicate_event_time(exc: IntegrityError) -> bool:
    diagnostic = getattr(exc.orig, "diag", None)
    if getattr(diagnostic, "constraint_name", None) == "uq_event_reminders_event_time":
        return True
    return str(exc.orig) == (
        "UNIQUE constraint failed: event_reminders.event_id, "
        "event_reminders.remind_at"
    )


def _is_duplicate_personal_time(exc: IntegrityError) -> bool:
    diagnostic = getattr(exc.orig, "diag", None)
    if (
        getattr(diagnostic, "constraint_name", None)
        == "uq_user_event_reminders_event_user_time"
    ):
        return True
    return str(exc.orig) == (
        "UNIQUE constraint failed: user_event_reminders.event_id, "
        "user_event_reminders.user_id, user_event_reminders.remind_at"
    )
