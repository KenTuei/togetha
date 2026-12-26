from datetime import datetime, timezone
from enum import Enum
from typing import Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from app.models.enums import RSVPStatus
from app.schemas.auth import normalize_email_address


class RSVPChoice(str, Enum):
    GOING = "going"
    MAYBE = "maybe"
    DECLINED = "declined"


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invitee_user_id: UUID | None = None
    guest_name: str | None = Field(default=None, min_length=1, max_length=120)
    guest_email: EmailStr | None = Field(default=None, max_length=320)
    expires_at: datetime | None = None

    @field_validator("guest_name")
    @classmethod
    def normalize_guest_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Guest name cannot be empty.")
        return value

    @field_validator("guest_email", mode="before")
    @classmethod
    def normalize_guest_email(cls, value):
        if isinstance(value, str):
            return normalize_email_address(value)
        return value

    @field_validator("expires_at")
    @classmethod
    def require_aware_expiry(cls, value: datetime | None) -> datetime | None:
        if value is not None and (
            value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValueError("Expiration must include a timezone offset.")
        return value

    @model_validator(mode="after")
    def validate_invitee(self) -> Self:
        if self.invitee_user_id is not None:
            if self.guest_name is not None or self.guest_email is not None:
                raise ValueError(
                    "Registered-user invitations cannot include guest details."
                )
        elif self.guest_name is None:
            raise ValueError("A guest name is required.")
        return self


class ShareLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def require_aware_expiry(cls, value: datetime | None) -> datetime | None:
        if value is not None and (
            value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValueError("Expiration must include a timezone offset.")
        return value


class InvitationCreatedRead(BaseModel):
    id: UUID
    event_id: UUID
    invitee_user_id: UUID | None
    guest_name: str | None = None
    guest_email: EmailStr | None = None
    expires_at: datetime | None
    created_at: datetime
    token: str

    model_config = ConfigDict(from_attributes=True)

    @field_validator("expires_at", "created_at", mode="before")
    @classmethod
    def normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class ShareLinkCreatedRead(BaseModel):
    id: UUID
    event_id: UUID
    expires_at: datetime | None
    disabled_at: datetime | None
    created_at: datetime
    token: str

    model_config = ConfigDict(from_attributes=True)

    @field_validator("expires_at", "disabled_at", "created_at", mode="before")
    @classmethod
    def normalize_timestamps(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class TokenLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=32, max_length=512)


class InvitationRSVPRequest(TokenLookup):
    status: RSVPChoice


class ShareLinkRSVPRequest(TokenLookup):
    status: RSVPChoice
    guest_name: str = Field(min_length=1, max_length=120)
    guest_email: EmailStr | None = Field(default=None, max_length=320)

    @field_validator("guest_name")
    @classmethod
    def normalize_guest_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Guest name cannot be empty.")
        return value

    @field_validator("guest_email", mode="before")
    @classmethod
    def normalize_guest_email(cls, value):
        if isinstance(value, str):
            return normalize_email_address(value)
        return value


class RegisteredRSVPRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: RSVPChoice


class GuestRSVPUpdateRequest(TokenLookup):
    status: RSVPChoice


class RSVPRead(BaseModel):
    id: UUID
    event_id: UUID
    status: RSVPChoice
    responded_at: datetime
    updated_at: datetime
    guest_access_token: str | None = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("status", mode="before")
    @classmethod
    def map_declined_status(cls, value):
        if value == RSVPStatus.CANT_MAKE_IT:
            return RSVPChoice.DECLINED
        if isinstance(value, RSVPStatus):
            return RSVPChoice(value.value)
        return value

    @field_validator("responded_at", "updated_at", mode="before")
    @classmethod
    def normalize_output_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
