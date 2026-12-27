from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.enums import EventStatus, NotificationType
from app.models.event import Event, EventCollaborator, EventReminder
from app.models.rsvp import RSVP, UserEventReminder
from app.models.user import User
from app.schemas.events import EventCreate, EventRSVPRead, EventUpdate
from app.services.notifications import notify_event_audience

_DUPLICATE_COLLABORATOR_INDEX = "uq_event_collaborators_event_user"


class EventNotFoundError(Exception):
    pass


class EventConflictError(Exception):
    pass


class EventValidationError(Exception):
    pass


class UserNotFoundError(Exception):
    pass


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _event_for_user(
    db: Session, event_id: UUID, user_id: UUID, *, for_update: bool = False
) -> Event:
    collaborator_exists = (
        select(EventCollaborator.id)
        .where(
            EventCollaborator.event_id == Event.id,
            EventCollaborator.user_id == user_id,
        )
        .exists()
    )
    statement = select(Event).where(
        Event.id == event_id,
        or_(Event.owner_id == user_id, collaborator_exists),
    )
    if for_update:
        statement = statement.with_for_update(of=Event)

    event = db.scalar(statement)
    if event is None:
        raise EventNotFoundError
    if for_update and event.owner_id != user_id:
        collaborator_id = db.scalar(
            select(EventCollaborator.id).where(
                EventCollaborator.event_id == event.id,
                EventCollaborator.user_id == user_id,
            )
        )
        if collaborator_id is None:
            raise EventNotFoundError
    return event


def _event_owned_by(
    db: Session, event_id: UUID, user_id: UUID, *, for_update: bool = False
) -> Event:
    statement = select(Event).where(
        Event.id == event_id, Event.owner_id == user_id
    )
    if for_update:
        statement = statement.with_for_update(of=Event)
    event = db.scalar(statement)
    if event is None:
        raise EventNotFoundError
    return event


def create_event(db: Session, owner: User, request: EventCreate) -> Event:
    values = request.model_dump()
    values["starts_at"] = _utc_datetime(values["starts_at"])
    values["ends_at"] = _utc_datetime(values["ends_at"])
    event = Event(
        owner_id=owner.id,
        status=EventStatus.DRAFT,
        **values,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def list_user_events(db: Session, user_id: UUID) -> list[Event]:
    statement = (
        select(Event)
        .outerjoin(EventCollaborator, EventCollaborator.event_id == Event.id)
        .where(
            or_(
                Event.owner_id == user_id,
                EventCollaborator.user_id == user_id,
            )
        )
        .distinct()
        .order_by(Event.starts_at, Event.id)
    )
    return list(db.scalars(statement).all())


def get_event(db: Session, event_id: UUID, user_id: UUID) -> Event:
    return _event_for_user(db, event_id, user_id)


def list_event_rsvps(
    db: Session, event_id: UUID, user_id: UUID
) -> list[EventRSVPRead]:
    event = _event_for_user(db, event_id, user_id)
    rsvps = list(
        db.scalars(
            select(RSVP)
            .options(joinedload(RSVP.user))
            .where(RSVP.event_id == event.id)
            .order_by(RSVP.responded_at.desc(), RSVP.id)
        ).all()
    )
    return [
        EventRSVPRead(
            id=rsvp.id,
            event_id=rsvp.event_id,
            status=rsvp.status,
            guest_name=rsvp.guest_name if rsvp.user_id is None else None,
            guest_email=rsvp.guest_email if rsvp.user_id is None else None,
            registered_user_id=rsvp.user_id,
            registered_user_display_name=(
                rsvp.user.display_name if rsvp.user is not None else None
            ),
            responded_at=rsvp.responded_at,
            created_at=rsvp.created_at,
            updated_at=rsvp.updated_at,
        )
        for rsvp in rsvps
    ]


def update_event(
    db: Session, event_id: UUID, user_id: UUID, request: EventUpdate
) -> Event:
    event = _event_for_user(db, event_id, user_id, for_update=True)
    if event.status == EventStatus.CANCELLED:
        raise EventConflictError

    values = request.model_dump(exclude_unset=True)
    starts_at = values.get("starts_at", _utc_datetime(event.starts_at))
    ends_at = values.get("ends_at", _utc_datetime(event.ends_at))
    if _utc_datetime(starts_at) >= _utc_datetime(ends_at):
        raise EventValidationError

    changed_values = {}
    for field, value in values.items():
        if field in {"starts_at", "ends_at"}:
            value = _utc_datetime(value)
        current_value = getattr(event, field)
        if field in {"starts_at", "ends_at"}:
            current_value = _utc_datetime(current_value)
        if current_value != value:
            changed_values[field] = value
            setattr(event, field, value)

    if changed_values and event.status == EventStatus.PUBLISHED:
        notify_event_audience(
            db,
            event,
            actor_user_id=user_id,
            notification_type=NotificationType.EVENT_UPDATE,
            title=f"Event updated: {event.title}",
            body=f"The details for {event.title} have changed.",
            idempotency_key=f"event-updated:{event.id}:{uuid4()}",
        )

    db.commit()
    db.refresh(event)
    return event


def publish_event(db: Session, event_id: UUID, user_id: UUID) -> Event:
    event = _event_owned_by(db, event_id, user_id, for_update=True)
    if event.status != EventStatus.DRAFT:
        raise EventConflictError

    event.status = EventStatus.PUBLISHED
    event.published_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(event)
    return event


def cancel_event(db: Session, event_id: UUID, user_id: UUID) -> Event:
    event = _event_owned_by(db, event_id, user_id, for_update=True)
    if event.status == EventStatus.CANCELLED:
        raise EventConflictError

    was_published = event.status == EventStatus.PUBLISHED
    now = datetime.now(timezone.utc)
    event.status = EventStatus.CANCELLED
    event.cancelled_at = now
    for reminder_model in (EventReminder, UserEventReminder):
        db.execute(
            update(reminder_model)
            .where(
                reminder_model.event_id == event.id,
                reminder_model.sent_at.is_(None),
                reminder_model.cancelled_at.is_(None),
            )
            .values(cancelled_at=now)
        )
    if was_published:
        notify_event_audience(
            db,
            event,
            actor_user_id=user_id,
            notification_type=NotificationType.EVENT_CANCELLED,
            title=f"Event cancelled: {event.title}",
            body=f"{event.title} has been cancelled.",
            idempotency_key=f"event-cancelled:{event.id}",
        )
    db.commit()
    db.refresh(event)
    return event


def add_collaborator(
    db: Session, event_id: UUID, owner_id: UUID, collaborator_id: UUID
) -> User:
    event = _event_owned_by(db, event_id, owner_id, for_update=True)
    if event.status == EventStatus.CANCELLED:
        raise EventConflictError
    if collaborator_id == owner_id:
        raise EventConflictError

    user = db.get(User, collaborator_id)
    if user is None or not user.is_active:
        raise UserNotFoundError

    existing = db.scalar(
        select(EventCollaborator).where(
            EventCollaborator.event_id == event.id,
            EventCollaborator.user_id == collaborator_id,
        )
    )
    if existing is not None:
        db.commit()
        return user

    db.add(
        EventCollaborator(
            event_id=event.id,
            user_id=user.id,
            added_by_user_id=owner_id,
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if not _is_duplicate_collaborator_error(exc):
            raise
        existing = db.scalar(
            select(EventCollaborator).where(
                EventCollaborator.event_id == event.id,
                EventCollaborator.user_id == collaborator_id,
            )
        )
        if existing is None:
            raise
    return user


def remove_collaborator(
    db: Session, event_id: UUID, owner_id: UUID, collaborator_id: UUID
) -> None:
    event = _event_owned_by(db, event_id, owner_id, for_update=True)
    collaborator = db.scalar(
        select(EventCollaborator).where(
            EventCollaborator.event_id == event.id,
            EventCollaborator.user_id == collaborator_id,
        )
    )
    if collaborator is None:
        raise EventNotFoundError
    db.delete(collaborator)
    db.commit()


def _is_duplicate_collaborator_error(exc: IntegrityError) -> bool:
    diagnostic = getattr(exc.orig, "diag", None)
    if getattr(diagnostic, "constraint_name", None) == _DUPLICATE_COLLABORATOR_INDEX:
        return True
    return str(exc.orig) == (
        "UNIQUE constraint failed: event_collaborators.event_id, "
        "event_collaborators.user_id"
    )
