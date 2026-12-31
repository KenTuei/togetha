import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import settings


def test_user_role_migration_postgres_upgrade_and_downgrade(monkeypatch):
    database_url_text = os.getenv("TOGETHA_TEST_DATABASE_URL")
    if not database_url_text:
        pytest.skip("TOGETHA_TEST_DATABASE_URL is not set")

    database_url = make_url(database_url_text)
    if database_url.get_backend_name() != "postgresql":
        pytest.fail("TOGETHA_TEST_DATABASE_URL must point to PostgreSQL")
    if database_url.database != "togetha_admin_migration_test":
        pytest.fail(
            "TOGETHA_TEST_DATABASE_URL must use the "
            "'togetha_admin_migration_test' database"
        )
    if database_url.drivername == "postgresql":
        database_url = database_url.set(drivername="postgresql+psycopg")

    monkeypatch.setattr(settings, "postgres_db", database_url.database)
    monkeypatch.setattr(settings, "postgres_user", database_url.username)
    monkeypatch.setattr(settings, "postgres_password", SecretStr(database_url.password or ""))
    monkeypatch.setattr(settings, "postgres_host", database_url.host or "localhost")
    monkeypatch.setattr(settings, "postgres_port", database_url.port or 5432)

    engine = create_engine(database_url, connect_args={"connect_timeout": 5})

    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))

    try:
        with engine.connect() as connection:
            actual_database_name = connection.scalar(text("SELECT current_database()"))
        if actual_database_name != "togetha_admin_migration_test":
            pytest.fail(
                "TOGETHA_TEST_DATABASE_URL connected to a database other than "
                "'togetha_admin_migration_test'"
            )

        command.downgrade(config, "base")
        command.upgrade(config, "0003_notifications_reminders")

        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO users (
                        id, email, password_hash, display_name, is_active,
                        created_at, updated_at
                    )
                    VALUES (
                        gen_random_uuid(),
                        :email,
                        'test-only-password-hash',
                        'Migration Test',
                        true,
                        now(),
                        now()
                    )
                    """
                ),
                {"email": "role-migration-test@example.invalid"},
            )

        command.upgrade(config, "0004_user_roles")

        with engine.connect() as connection:
            role = connection.scalar(
                text(
                    """
                    SELECT role::text
                    FROM users
                    WHERE email = 'role-migration-test@example.invalid'
                    """
                )
            )
            assert role == "user"

            enum_values = [
                row[0]
                for row in connection.execute(
                    text(
                        """
                        SELECT enumlabel
                        FROM pg_enum
                        JOIN pg_type ON pg_enum.enumtypid = pg_type.oid
                        WHERE pg_type.typname = 'user_role'
                        ORDER BY enumsortorder
                        """
                    )
                ).all()
            ]
            assert enum_values == ["user", "admin"]

        command.downgrade(config, "0003_notifications_reminders")

        with engine.connect() as connection:
            role_column = connection.scalar(
                text(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'users'
                      AND column_name = 'role'
                    """
                )
            )
            assert role_column == 0

            enum_type = connection.scalar(
                text(
                    """
                    SELECT COUNT(*)
                    FROM pg_type
                    WHERE typname = 'user_role'
                    """
                )
            )
            assert enum_type == 0
    finally:
        engine.dispose()
