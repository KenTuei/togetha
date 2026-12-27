from datetime import datetime, timezone
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from app.models.enums import NotificationType


class NotificationRead(BaseModel):
    id: UUID
    event_id: UUID | None
    notification_type: NotificationType
    title: str
    body: str
    read_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator("read_at", "created_at", mode="before")
    @classmethod
    def normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class UnreadNotificationCount(BaseModel):
    count: int


class ReadAllNotificationsResult(BaseModel):
    updated_count: int


class NotificationPage(BaseModel):
    items: list[NotificationRead]
    offset: int
    limit: int
    total: int
