from sqlalchemy.orm import configure_mappers

from app import models
from app.db.base import Base


def test_all_models_register_with_metadata() -> None:
    configure_mappers()

    assert set(Base.metadata.tables) == {
        "users",
        "auth_sessions",
        "events",
        "event_collaborators",
        "invitations",
        "event_share_links",
        "rsvps",
        "notifications",
        "event_reminders",
        "user_event_reminders",
    }


def test_event_visibility_excludes_public_events() -> None:
    assert {visibility.value for visibility in models.EventVisibility} == {
        "private",
        "link_only",
    }


def test_user_role_has_only_user_and_admin() -> None:
    assert {role.value for role in models.UserRole} == {"user", "admin"}


def test_user_role_column_is_required_and_defaults_to_user() -> None:
    role_column = models.User.__table__.columns["role"]

    assert role_column.nullable is False
    assert role_column.default is not None
    assert role_column.server_default is not None


def test_rsvp_enforces_guest_identity_and_event_invitation_pair() -> None:
    constraints = {
        constraint.name for constraint in Base.metadata.tables["rsvps"].constraints
    }

    assert "ck_rsvps_identity" in constraints
    assert "fk_rsvps_invitation_event" in constraints


def test_notification_and_reminder_delivery_state_is_persisted() -> None:
    notification_columns = Base.metadata.tables["notifications"].columns
    reminder_columns = Base.metadata.tables["event_reminders"].columns
    personal_reminder_columns = Base.metadata.tables["user_event_reminders"].columns

    assert "idempotency_key" in notification_columns
    for columns in (reminder_columns, personal_reminder_columns):
        assert {"attempts", "cancelled_at", "last_error", "next_attempt_at"} <= set(
            columns.keys()
        )
