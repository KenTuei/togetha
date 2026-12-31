from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.enums import RSVPStatus, enum_type


class RSVP(Base):
    __tablename__ = "rsvps"
    __table_args__ = (
        ForeignKeyConstraint(
            ["invitation_id", "event_id"],
            ["invitations.id", "invitations.event_id"],
            name="fk_rsvps_invitation_event",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(user_id IS NOT NULL AND access_token_hash IS NULL) OR "
            "(user_id IS NULL AND access_token_hash IS NOT NULL)",
            name="ck_rsvps_identity",
        ),
        CheckConstraint(
            "user_id IS NOT NULL OR guest_name IS NOT NULL",
            name="ck_rsvps_guest_name",
        ),
        CheckConstraint(
            "access_token_hash IS NULL OR length(access_token_hash) = 64",
            name="ck_rsvps_access_token_hash_length",
        ),
        Index("uq_rsvps_event_user", "event_id", "user_id", unique=True),
        Index("uq_rsvps_event_invitation", "event_id", "invitation_id", unique=True),
        Index("ix_rsvps_event_status", "event_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    invitation_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    guest_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    guest_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    access_token_hash: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True
    )
    status: Mapped[RSVPStatus] = mapped_column(
        enum_type(RSVPStatus, "rsvp_status"), nullable=False
    )
    responded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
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

    event: Mapped["Event"] = relationship(back_populates="rsvps")
    invitation: Mapped["Invitation | None"] = relationship(
        back_populates="rsvp",
        foreign_keys=[invitation_id],
        overlaps="event,rsvps",
    )
    user: Mapped["User | None"] = relationship(back_populates="rsvps")


class UserEventReminder(Base):
    __tablename__ = "user_event_reminders"
    __table_args__ = (
        Index(
            "uq_user_event_reminders_event_user_time",
            "event_id",
            "user_id",
            "remind_at",
            unique=True,
        ),
        Index(
            "ix_user_event_reminders_due",
            "sent_at",
            "cancelled_at",
            "next_attempt_at",
            "remind_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    remind_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempts: Mapped[int] = mapped_column(default=0, server_default="0", nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    event: Mapped["Event"] = relationship(back_populates="user_reminders")
    user: Mapped["User"] = relationship(back_populates="personal_event_reminders")


if TYPE_CHECKING:
    from app.models.event import Event
    from app.models.invitation import Invitation
    from app.models.user import User
