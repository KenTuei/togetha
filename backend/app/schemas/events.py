from datetime import datetime, timezone
from decimal import Decimal
from typing import Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.models.enums import EventStatus, EventVisibility, RSVPStatus


def _validate_timezone(value: str) -> str:
    value = value.strip()
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("A valid IANA timezone is required.") from None
    return value


def _validate_aware_datetime(value: datetime | None) -> datetime | None:
    if value is not None and (
        value.tzinfo is None or value.utcoffset() is None
    ):
        raise ValueError("Event datetimes must include a timezone offset.")
    return value


def _validate_datetime_range(starts_at: datetime, ends_at: datetime) -> None:
    if starts_at.astimezone(timezone.utc) >= ends_at.astimezone(timezone.utc):
        raise ValueError("Event end must be later than its start.")


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class EventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    visibility: EventVisibility = EventVisibility.PRIVATE
    starts_at: datetime
    ends_at: datetime
    timezone: str = Field(min_length=1, max_length=64)
    all_day: bool = False
    capacity: int | None = Field(default=None, gt=0)
    location_name: str | None = Field(default=None, max_length=200)
    location_address: str | None = Field(default=None, max_length=500)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Event title cannot be empty.")
        return value

    @field_validator("description", "location_name", "location_address")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_timezone_offset(cls, value: datetime) -> datetime:
        return _validate_aware_datetime(value)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @model_validator(mode="after")
    def validate_event_details(self) -> Self:
        _validate_datetime_range(self.starts_at, self.ends_at)
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be supplied together.")
        return self


class EventUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10_000)
    visibility: EventVisibility | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    all_day: bool | None = None
    capacity: int | None = Field(default=None, gt=0)
    location_name: str | None = Field(default=None, max_length=200)
    location_address: str | None = Field(default=None, max_length=500)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("Event title cannot be null.")
        value = value.strip()
        if not value:
            raise ValueError("Event title cannot be empty.")
        return value

    @field_validator("visibility", "all_day")
    @classmethod
    def require_non_null_value(cls, value):
        if value is None:
            raise ValueError("This field cannot be null.")
        return value

    @field_validator("starts_at", "ends_at")
    @classmethod
    def require_timezone_offset(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is None:
            raise ValueError("Event datetimes cannot be null.")
        return _validate_aware_datetime(value)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Timezone cannot be null.")
        return _validate_timezone(value)

    @field_validator("description", "location_name", "location_address")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @model_validator(mode="after")
    def validate_partial_event_details(self) -> Self:
        fields = self.model_fields_set
        if not fields:
            raise ValueError("At least one event field must be provided.")
        if ("latitude" in fields) != ("longitude" in fields):
            raise ValueError("Latitude and longitude must be updated together.")
        if (
            "latitude" in fields
            and ((self.latitude is None) != (self.longitude is None))
        ):
            raise ValueError("Latitude and longitude must be supplied together.")
        if self.starts_at is not None and self.ends_at is not None:
            _validate_datetime_range(self.starts_at, self.ends_at)
        return self


class EventRead(BaseModel):
    id: UUID
    title: str
    description: str | None
    status: EventStatus
    visibility: EventVisibility
    starts_at: datetime
    ends_at: datetime
    timezone: str
    all_day: bool
    capacity: int | None
    location_name: str | None
    location_address: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    published_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator(
        "starts_at",
        "ends_at",
        "published_at",
        "cancelled_at",
        "created_at",
        "updated_at",
        mode="before",
    )
    @classmethod
    def normalize_output_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    @field_serializer("latitude", "longitude")
    def serialize_coordinates(self, value: Decimal | None) -> float | None:
        return float(value) if value is not None else None


class CollaboratorRead(BaseModel):
    user_id: UUID
    display_name: str


class EventRSVPRead(BaseModel):
    id: UUID
    event_id: UUID
    status: RSVPStatus
    guest_name: str | None
    guest_email: str | None
    registered_user_id: UUID | None
    registered_user_display_name: str | None
    responded_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_validator(
        "responded_at",
        "created_at",
        "updated_at",
        mode="before",
    )
    @classmethod
    def normalize_output_datetime(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
