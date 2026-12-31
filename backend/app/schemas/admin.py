from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import UserRole


class AdminOverview(BaseModel):
    total_users: int
    active_users: int
    inactive_users: int
    total_events: int
    published_events: int
    cancelled_events: int
    total_rsvps: int


class AdminUserRead(BaseModel):
    id: UUID
    email: str
    display_name: str
    is_active: bool
    role: UserRole
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AdminUserList(BaseModel):
    items: list[AdminUserRead]
    total: int
    page: int
    page_size: int


class AdminUserDetail(AdminUserRead):
    event_count: int
    rsvp_count: int
    active_session_count: int


class AdminUserStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool


class AdminUserRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: UserRole
