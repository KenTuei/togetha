from datetime import datetime, timezone
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EventReminderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minutes_before: int = Field(ge=5, le=43_200)


class EventReminderUpdate(EventReminderCreate):
    pass


class EventReminderRead(BaseModel):
    id: UUID
    event_id: UUID
    remind_at: datetime
    sent_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator(
        "remind_at", "sent_at", "cancelled_at", "created_at", mode="before"
    )
    @classmethod
    def normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class PersonalReminderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    remind_at: datetime

    @field_validator("remind_at")
    @classmethod
    def require_aware_remind_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Reminder time must include a timezone offset.")
        return value


class PersonalReminderUpdate(PersonalReminderCreate):
    pass


class PersonalReminderRead(BaseModel):
    id: UUID
    event_id: UUID
    remind_at: datetime
    sent_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator(
        "remind_at", "sent_at", "cancelled_at", "created_at", mode="before"
    )
    @classmethod
    def normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
