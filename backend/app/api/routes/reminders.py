from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.reminders import (
    EventReminderCreate,
    EventReminderRead,
    EventReminderUpdate,
    PersonalReminderCreate,
    PersonalReminderRead,
    PersonalReminderUpdate,
)
from app.services.events import EventNotFoundError
from app.services.reminders import (
    ReminderConflictError,
    ReminderNotFoundError,
    ReminderValidationError,
    create_event_reminder,
    create_personal_reminder,
    delete_event_reminder,
    delete_personal_reminder,
    list_event_reminders,
    list_personal_reminders,
    update_event_reminder,
    update_personal_reminder,
)

router = APIRouter(tags=["reminders"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Event or reminder not found.",
    )


def _conflict() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="The reminder or event is no longer available.",
    )


def _invalid_reminder_time() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="The reminder time must be in the future and before the event ends.",
    )


@router.post(
    "/events/{event_id}/reminders",
    response_model=EventReminderRead,
    status_code=status.HTTP_201_CREATED,
)
def create_event_wide_reminder(
    event_id: UUID,
    request: EventReminderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EventReminderRead:
    try:
        return EventReminderRead.model_validate(
            create_event_reminder(db, event_id, current_user.id, request)
        )
    except EventNotFoundError:
        raise _not_found() from None
    except ReminderConflictError:
        raise _conflict() from None
    except ReminderValidationError:
        raise _invalid_reminder_time() from None


@router.get(
    "/events/{event_id}/reminders",
    response_model=list[EventReminderRead],
)
def get_event_wide_reminders(
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[EventReminderRead]:
    try:
        reminders = list_event_reminders(db, event_id, current_user.id)
    except EventNotFoundError:
        raise _not_found() from None
    return [EventReminderRead.model_validate(reminder) for reminder in reminders]


@router.patch(
    "/events/{event_id}/reminders/{reminder_id}",
    response_model=EventReminderRead,
)
def patch_event_wide_reminder(
    event_id: UUID,
    reminder_id: UUID,
    request: EventReminderUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> EventReminderRead:
    try:
        reminder = update_event_reminder(
            db, event_id, reminder_id, current_user.id, request
        )
    except (EventNotFoundError, ReminderNotFoundError):
        raise _not_found() from None
    except ReminderConflictError:
        raise _conflict() from None
    except ReminderValidationError:
        raise _invalid_reminder_time() from None
    return EventReminderRead.model_validate(reminder)


@router.delete(
    "/events/{event_id}/reminders/{reminder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_event_wide_reminder(
    event_id: UUID,
    reminder_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    try:
        delete_event_reminder(db, event_id, reminder_id, current_user.id)
    except (EventNotFoundError, ReminderNotFoundError):
        raise _not_found() from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/events/{event_id}/my-reminders",
    response_model=PersonalReminderRead,
    status_code=status.HTTP_201_CREATED,
)
def create_my_event_reminder(
    event_id: UUID,
    request: PersonalReminderCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PersonalReminderRead:
    try:
        reminder = create_personal_reminder(
            db, event_id, current_user.id, request
        )
    except EventNotFoundError:
        raise _not_found() from None
    except ReminderConflictError:
        raise _conflict() from None
    except ReminderValidationError:
        raise _invalid_reminder_time() from None
    return PersonalReminderRead.model_validate(reminder)


@router.get(
    "/events/{event_id}/my-reminders",
    response_model=list[PersonalReminderRead],
)
def get_my_event_reminders(
    event_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PersonalReminderRead]:
    try:
        reminders = list_personal_reminders(db, current_user.id, event_id=event_id)
    except EventNotFoundError:
        raise _not_found() from None
    return [PersonalReminderRead.model_validate(reminder) for reminder in reminders]


@router.get("/me/reminders", response_model=list[PersonalReminderRead])
def get_my_reminders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PersonalReminderRead]:
    reminders = list_personal_reminders(db, current_user.id)
    return [PersonalReminderRead.model_validate(reminder) for reminder in reminders]


@router.patch(
    "/me/reminders/{reminder_id}",
    response_model=PersonalReminderRead,
)
def patch_my_reminder(
    reminder_id: UUID,
    request: PersonalReminderUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PersonalReminderRead:
    try:
        reminder = update_personal_reminder(
            db, reminder_id, current_user.id, request
        )
    except (EventNotFoundError, ReminderNotFoundError):
        raise _not_found() from None
    except ReminderConflictError:
        raise _conflict() from None
    except ReminderValidationError:
        raise _invalid_reminder_time() from None
    return PersonalReminderRead.model_validate(reminder)


@router.delete("/me/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_my_reminder(
    reminder_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    try:
        delete_personal_reminder(db, reminder_id, current_user.id)
    except ReminderNotFoundError:
        raise _not_found() from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)
