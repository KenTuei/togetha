from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import UserRole, enum_type


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    role: Mapped[UserRole] = mapped_column(
        enum_type(UserRole, "user_role"),
        default=UserRole.USER,
        server_default="user",
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    __table_args__ = (Index("uq_users_email_lower", func.lower(email), unique=True),)

    owned_events: Mapped[list["Event"]] = relationship(
        back_populates="owner", passive_deletes=True
    )
    auth_sessions: Mapped[list["AuthSession"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    collaborations: Mapped[list["EventCollaborator"]] = relationship(
        back_populates="user",
        foreign_keys="EventCollaborator.user_id",
        passive_deletes=True,
    )
    sent_invitations: Mapped[list["Invitation"]] = relationship(
        back_populates="inviter", foreign_keys="Invitation.inviter_id"
    )
    received_invitations: Mapped[list["Invitation"]] = relationship(
        back_populates="invitee_user", foreign_keys="Invitation.invitee_user_id"
    )
    rsvps: Mapped[list["RSVP"]] = relationship(
        back_populates="user", passive_deletes=True
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="user", passive_deletes=True
    )
    created_event_reminders: Mapped[list["EventReminder"]] = relationship(
        back_populates="created_by", passive_deletes=True
    )
    personal_event_reminders: Mapped[list["UserEventReminder"]] = relationship(
        back_populates="user", passive_deletes=True
    )


if TYPE_CHECKING:
    from app.models.auth_session import AuthSession
    from app.models.event import Event, EventCollaborator, EventReminder
    from app.models.invitation import Invitation
    from app.models.notification import Notification
    from app.models.rsvp import RSVP, UserEventReminder
