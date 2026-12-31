"""Add database-backed user roles."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_user_roles"
down_revision: Union[str, None] = "0003_notifications_reminders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE TYPE user_role AS ENUM ('user', 'admin')")
    op.add_column(
        "users",
        sa.Column(
            "role",
            sa.Enum(
                "user",
                "admin",
                name="user_role",
                create_type=False,
            ),
            server_default=sa.text("'user'::user_role"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "role")
    op.execute("DROP TYPE user_role")
