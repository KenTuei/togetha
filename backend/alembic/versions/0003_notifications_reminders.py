"""Add notification idempotency and reminder retry state."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_notifications_reminders"
down_revision: Union[str, None] = "0002_auth_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "notifications",
        sa.Column("idempotency_key", sa.String(length=200), nullable=True),
    )
    op.create_index(
        "uq_notifications_idempotency_key",
        "notifications",
        ["idempotency_key"],
        unique=True,
    )

    for table_name in ("event_reminders", "user_event_reminders"):
        op.add_column(
            table_name,
            sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            table_name,
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            table_name,
            sa.Column(
                "attempts",
                sa.Integer(),
                server_default=sa.text("0"),
                nullable=False,
            ),
        )
        op.add_column(
            table_name,
            sa.Column("last_error", sa.String(length=1000), nullable=True),
        )

    op.create_index(
        "ix_event_reminders_due",
        "event_reminders",
        ["sent_at", "cancelled_at", "next_attempt_at", "remind_at"],
    )
    op.drop_index("ix_user_event_reminders_due", table_name="user_event_reminders")
    op.create_index(
        "ix_user_event_reminders_due",
        "user_event_reminders",
        ["sent_at", "cancelled_at", "next_attempt_at", "remind_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_user_event_reminders_due", table_name="user_event_reminders")
    op.create_index(
        "ix_user_event_reminders_due",
        "user_event_reminders",
        ["sent_at", "remind_at"],
    )
    op.drop_index("ix_event_reminders_due", table_name="event_reminders")

    for table_name in ("user_event_reminders", "event_reminders"):
        op.drop_column(table_name, "last_error")
        op.drop_column(table_name, "attempts")
        op.drop_column(table_name, "next_attempt_at")
        op.drop_column(table_name, "cancelled_at")

    op.drop_index(
        "uq_notifications_idempotency_key",
        table_name="notifications",
    )
    op.drop_column("notifications", "idempotency_key")
