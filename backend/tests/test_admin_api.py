from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.auth_session import AuthSession
from app.models.enums import EventStatus, RSVPStatus, UserRole
from app.models.event import Event
from app.models.rsvp import RSVP
from app.models.user import User
from app.services.admin import (
    AdminActionConflictError,
    set_admin_user_role,
    set_admin_user_status,
)


@pytest.fixture
def db_factory(monkeypatch):
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("admin-api-test-secret-key-with-at-least-32-characters"),
    )
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(db_factory):
    def override_get_db():
        with db_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def add_user(
    db,
    *,
    email: str,
    display_name: str,
    role: UserRole = UserRole.USER,
    is_active: bool = True,
) -> User:
    user = User(
        email=email,
        password_hash="unused",
        display_name=display_name,
        role=role,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def auth_headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_overview_uses_aggregate_counts(client: TestClient, db_factory):
    with db_factory() as db:
        admin = add_user(db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN)
        add_user(db, email="inactive@example.com", display_name="Inactive", is_active=False)
        published = Event(
            owner_id=admin.id,
            title="Published",
            status=EventStatus.PUBLISHED,
            starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ends_at=datetime.now(timezone.utc) + timedelta(days=2),
            timezone="UTC",
        )
        cancelled = Event(
            owner_id=admin.id,
            title="Cancelled",
            status=EventStatus.CANCELLED,
            starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ends_at=datetime.now(timezone.utc) + timedelta(days=2),
            timezone="UTC",
        )
        db.add_all([published, cancelled])
        db.flush()
        db.add(
            RSVP(
                event_id=published.id,
                user_id=admin.id,
                status=RSVPStatus.GOING,
            )
        )
        db.commit()

        response = client.get("/api/admin/overview", headers=auth_headers(admin))

    assert response.status_code == 200
    assert response.json() == {
        "total_users": 2,
        "active_users": 1,
        "inactive_users": 1,
        "total_events": 2,
        "published_events": 1,
        "cancelled_events": 1,
        "total_rsvps": 1,
    }


def test_admin_access_normal_user_rejection_and_unauthenticated_rejection(
    client: TestClient, db_factory
):
    with db_factory() as db:
        admin = add_user(
            db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN
        )
        normal = add_user(
            db, email="normal@example.com", display_name="Normal"
        )

    assert client.get("/api/admin/users", headers=auth_headers(admin)).status_code == 200
    assert client.get("/api/admin/users", headers=auth_headers(normal)).status_code == 403
    assert client.get("/api/admin/users").status_code == 401


def test_search_pagination_and_filters(client: TestClient, db_factory):
    with db_factory() as db:
        admin = add_user(
            db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN
        )
        add_user(db, email="alice@example.com", display_name="Alice")
        add_user(db, email="bob@example.com", display_name="Bob")

        response = client.get(
            "/api/admin/users",
            params={
                "search": "ali",
                "role": "user",
                "is_active": "true",
                "page": 1,
                "page_size": 1,
            },
            headers=auth_headers(admin),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert [item["email"] for item in body["items"]] == ["alice@example.com"]
    assert "password_hash" not in response.text


def test_user_detail_retrieval(client: TestClient, db_factory):
    with db_factory() as db:
        admin = add_user(
            db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN
        )
        user = add_user(db, email="user@example.com", display_name="User")
        event = Event(
            owner_id=user.id,
            title="Event",
            status=EventStatus.PUBLISHED,
            starts_at=datetime.now(timezone.utc) + timedelta(days=1),
            ends_at=datetime.now(timezone.utc) + timedelta(days=2),
            timezone="UTC",
        )
        db.add(event)
        db.flush()
        db.add(
            RSVP(
                event_id=event.id,
                user_id=user.id,
                status=RSVPStatus.GOING,
            )
        )
        db.commit()

        response = client.get(
            f"/api/admin/users/{user.id}", headers=auth_headers(admin)
        )

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "user@example.com"
    assert body["event_count"] == 1
    assert body["rsvp_count"] == 1
    assert body["active_session_count"] == 0


def test_activation_and_deactivation_revoke_sessions(
    client: TestClient, db_factory
):
    with db_factory() as db:
        admin = add_user(
            db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN
        )
        user = add_user(db, email="user@example.com", display_name="User")
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash="a" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        db.commit()

        deactivated = client.patch(
            f"/api/admin/users/{user.id}/status",
            json={"is_active": False},
            headers=auth_headers(admin),
        )
        assert deactivated.status_code == 200
        assert deactivated.json()["is_active"] is False

        activated = client.patch(
            f"/api/admin/users/{user.id}/status",
            json={"is_active": True},
            headers=auth_headers(admin),
        )
        assert activated.status_code == 200
        assert activated.json()["is_active"] is True

        session = db.scalar(select(AuthSession))
        assert session is not None
        assert session.revoked_at is not None


def test_role_promotion_and_demotion_revoke_sessions(
    client: TestClient, db_factory
):
    with db_factory() as db:
        admin = add_user(
            db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN
        )
        user = add_user(db, email="user@example.com", display_name="User")
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash="b" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        db.commit()

        promoted = client.patch(
            f"/api/admin/users/{user.id}/role",
            json={"role": "admin"},
            headers=auth_headers(admin),
        )
        assert promoted.status_code == 200
        assert promoted.json()["role"] == "admin"

        demoted = client.patch(
            f"/api/admin/users/{user.id}/role",
            json={"role": "user"},
            headers=auth_headers(admin),
        )
        assert demoted.status_code == 200
        assert demoted.json()["role"] == "user"

        session = db.scalar(select(AuthSession))
        assert session is not None
        assert session.revoked_at is not None


def test_last_admin_and_self_protection(client: TestClient, db_factory):
    with db_factory() as db:
        admin = add_user(
            db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN
        )

        self_status = client.patch(
            f"/api/admin/users/{admin.id}/status",
            json={"is_active": False},
            headers=auth_headers(admin),
        )
        assert self_status.status_code == 409

        last_admin_status = client.patch(
            f"/api/admin/users/{admin.id}/role",
            json={"role": "user"},
            headers=auth_headers(admin),
        )
        assert last_admin_status.status_code == 409

        self_role = client.patch(
            f"/api/admin/users/{admin.id}/role",
            json={"role": "user"},
            headers=auth_headers(admin),
        )
        assert self_role.status_code == 409

        with pytest.raises(AdminActionConflictError):
            set_admin_user_role(
                db,
                user_id=admin.id,
                role=UserRole.USER,
                current_admin_id=uuid4(),
            )
        with pytest.raises(AdminActionConflictError):
            set_admin_user_status(
                db,
                user_id=admin.id,
                is_active=False,
                current_admin_id=uuid4(),
            )


def test_uuid_validation_and_invalid_filters(client: TestClient, db_factory):
    with db_factory() as db:
        admin = add_user(
            db, email="admin@example.com", display_name="Admin", role=UserRole.ADMIN
        )

    assert client.get(
        "/api/admin/users/not-a-uuid", headers=auth_headers(admin)
    ).status_code == 422
    assert client.get(
        "/api/admin/users",
        params={"page": 0},
        headers=auth_headers(admin),
    ).status_code == 422
    assert client.get(
        "/api/admin/users",
        params={"role": "owner"},
        headers=auth_headers(admin),
    ).status_code == 422
