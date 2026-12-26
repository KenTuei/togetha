from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Invitation(Base):
    __tablename__ = "invitations"
    __table_args__ = (
        UniqueConstraint("id", "event_id", name="uq_invitations_id_event"),
        CheckConstraint(
            "length(token_hash) = 64", name="ck_invitations_token_hash_length"
        ),
        Index(
            "uq_invitations_event_invitee_user",
            "event_id",
            "invitee_user_id",
            unique=True,
            postgresql_where=text(
                "invitee_user_id IS NOT NULL AND revoked_at IS NULL"
            ),
        ),
        Index("ix_invitations_event_revoked_expires", "event_id", "revoked_at", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    inviter_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    invitee_user_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    invitee_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    invitee_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    event: Mapped["Event"] = relationship(back_populates="invitations")
    inviter: Mapped["User"] = relationship(
        back_populates="sent_invitations", foreign_keys=[inviter_id]
    )
    invitee_user: Mapped["User | None"] = relationship(
        back_populates="received_invitations", foreign_keys=[invitee_user_id]
    )
    rsvp: Mapped["RSVP | None"] = relationship(
        back_populates="invitation",
        foreign_keys="RSVP.invitation_id",
        uselist=False,
        passive_deletes=True,
    )


class EventShareLink(Base):
    __tablename__ = "event_share_links"
    __table_args__ = (
        CheckConstraint(
            "length(token_hash) = 64", name="ck_event_share_links_token_hash_length"
        ),
        Index("ix_event_share_links_event_disabled", "event_id", "disabled_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("events.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    disabled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    event: Mapped["Event"] = relationship(back_populates="share_links")
    created_by: Mapped["User"] = relationship()


if TYPE_CHECKING:
    from app.models.event import Event
    from app.models.rsvp import RSVP
    from app.models.user import User
