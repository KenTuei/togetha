from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi import APIRouter, Depends, HTTPException
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_current_admin
from app.core.config import settings
from app.core.security import hash_refresh_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.auth_session import AuthSession
from app.models.enums import UserRole
from app.models.user import User
from app.services.auth import (
    UserNotFoundError,
    set_user_active,
    set_user_role,
)
from scripts.promote_existing_admin import (
    InactiveAccountError,
    promote_existing_admin,
    prompt_for_confirmation,
)


TEST_PASSWORD = "StrongPassword123"


@pytest.fixture
def db_factory(monkeypatch):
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
def client(db_factory, monkeypatch):
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("admin-test-secret-key-with-at-least-32-characters"),
    )

    def override_get_db():
        with db_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register(client: TestClient, email: str = "admin-role@example.com") -> dict:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": TEST_PASSWORD,
            "display_name": "Admin Test",
        },
    )
    assert response.status_code == 201
    return response.json()


def login(client: TestClient, email: str = "admin-role@example.com") -> dict:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    return response.json()


def add_test_admin_route():
    router = APIRouter(prefix="/test-admin")

    @router.get("")
    def test_admin(
        current_admin: User = Depends(get_current_admin),
    ) -> dict:
        return {"id": str(current_admin.id)}

    previous_routes = list(app.router.routes)
    app.include_router(router)
    return previous_routes


def restore_test_routes(previous_routes):
    app.router.routes[:] = previous_routes


def test_user_role_enum_and_model_column_exist():
    assert {role.value for role in UserRole} == {"user", "admin"}
    role_column = User.__table__.columns["role"]
    assert role_column.nullable is False
    assert role_column.default is not None
    assert role_column.server_default is not None


def test_regular_user_is_rejected_by_admin_dependency(db_factory):
    with db_factory() as db:
        user = User(
            email="regular@example.com",
            password_hash="unused",
            display_name="Regular",
            is_active=True,
            role=UserRole.USER,
        )
        db.add(user)
        db.commit()

        with pytest.raises(HTTPException) as caught:
            get_current_admin(user)

        assert caught.value.status_code == 403


def test_admin_dependency_accepts_active_admin(db_factory):
    with db_factory() as db:
        user = User(
            email="admin@example.com",
            password_hash="unused",
            display_name="Admin",
            is_active=True,
            role=UserRole.ADMIN,
        )
        db.add(user)
        db.commit()

        assert get_current_admin(user).id == user.id


def test_demoted_admin_is_forbidden_by_http_admin_dependency(
    client: TestClient,
    db_factory,
):
    email = "demoted-admin@example.com"
    registered = register(client, email)
    tokens = login(client, email)
    previous_routes = add_test_admin_route()

    try:
        with db_factory() as db:
            user = db.get(User, UUID(registered["id"]))
            assert user is not None
            set_user_role(db, user.id, UserRole.ADMIN)

        authorized = client.get(
            "/test-admin",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert authorized.status_code == 200

        with db_factory() as db:
            user = db.get(User, UUID(registered["id"]))
            assert user is not None
            set_user_role(db, user.id, UserRole.USER)

        forbidden = client.get(
            "/test-admin",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["detail"] == "Administrator access required."
    finally:
        restore_test_routes(previous_routes)


def test_inactive_admin_is_unauthorized_by_http_admin_dependency(
    client: TestClient,
    db_factory,
):
    email = "inactive-admin@example.com"
    registered = register(client, email)
    tokens = login(client, email)
    previous_routes = add_test_admin_route()

    try:
        with db_factory() as db:
            user = db.get(User, UUID(registered["id"]))
            assert user is not None
            set_user_role(db, user.id, UserRole.ADMIN)
            set_user_active(db, user.id, False)

        unauthorized = client.get(
            "/test-admin",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert unauthorized.status_code == 401
        assert unauthorized.json()["detail"] == "Invalid or missing access token."
    finally:
        restore_test_routes(previous_routes)


def test_role_change_revokes_refresh_sessions_atomically(db_factory):
    with db_factory() as db:
        user = User(
            email="role-change@example.com",
            password_hash="unused",
            display_name="Role Change",
            is_active=True,
            role=UserRole.USER,
        )
        db.add(user)
        db.flush()
        db.add_all(
            [
                AuthSession(
                    user_id=user.id,
                    token_hash=f"{index:064d}",
                    expires_at=datetime.now(timezone.utc) + timedelta(days=30),
                )
                for index in (1, 2)
            ]
        )
        db.commit()

        updated = set_user_role(db, user.id, UserRole.ADMIN)
        db.expire_all()

        assert updated.role == UserRole.ADMIN
        sessions = list(db.scalars(select(AuthSession)).all())
        assert len(sessions) == 2
        assert all(session.revoked_at is not None for session in sessions)


def test_role_change_to_same_role_makes_no_changes(db_factory):
    with db_factory() as db:
        user = User(
            email="same-role@example.com",
            password_hash="unused",
            display_name="Same Role",
            is_active=True,
            role=UserRole.ADMIN,
        )
        db.add(user)
        db.commit()

        updated = set_user_role(db, user.id, UserRole.ADMIN)
        assert updated.role == UserRole.ADMIN


def test_suspension_revokes_refresh_sessions(db_factory):
    with db_factory() as db:
        user = User(
            email="suspended@example.com",
            password_hash="unused",
            display_name="Suspended",
            is_active=True,
            role=UserRole.USER,
        )
        db.add(user)
        db.flush()
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash="a" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        db.commit()

        updated = set_user_active(db, user.id, False)
        db.expire_all()

        assert updated.is_active is False
        session = db.scalar(select(AuthSession))
        assert session is not None
        assert session.revoked_at is not None


def test_bootstrap_requires_exact_confirmation(db_factory):
    with db_factory() as db:
        user = User(
            email="Bootstrap@Example.com",
            password_hash="unused",
            display_name="Bootstrap",
            is_active=True,
            role=UserRole.USER,
        )
        db.add(user)
        db.commit()

        with pytest.raises(ValueError):
            promote_existing_admin(
                db,
                "bootstrap@example.com",
                "PROMOTE wrong@example.com",
            )
        db.expire_all()
        assert db.get(User, user.id).role == UserRole.USER


def test_interactive_confirmation_uses_exact_normalized_phrase():
    prompts = []

    def input_fn(prompt):
        prompts.append(prompt)
        return "PROMOTE bootstrap@example.com"

    confirmation = prompt_for_confirmation(
        "bootstrap@example.com",
        input_fn=input_fn,
    )

    assert confirmation == "PROMOTE bootstrap@example.com"
    assert prompts == [
        "Type exactly 'PROMOTE bootstrap@example.com' to confirm: "
    ]


def test_interactive_confirmation_mismatch_is_rejected(db_factory):
    with db_factory() as db:
        user = User(
            email="interactive@example.com",
            password_hash="unused",
            display_name="Interactive",
            is_active=True,
            role=UserRole.USER,
        )
        db.add(user)
        db.commit()

        confirmation = prompt_for_confirmation(
            "interactive@example.com",
            input_fn=lambda _prompt: "PROMOTE wrong@example.com",
        )

        with pytest.raises(ValueError):
            promote_existing_admin(
                db,
                "interactive@example.com",
                confirmation,
            )
        db.expire_all()
        assert db.get(User, user.id).role == UserRole.USER


def test_bootstrap_rejects_inactive_account_without_changes(db_factory):
    with db_factory() as db:
        user = User(
            email="inactive-bootstrap@example.com",
            password_hash="unused",
            display_name="Inactive Bootstrap",
            is_active=False,
            role=UserRole.USER,
        )
        db.add(user)
        db.flush()
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash="d" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        db.commit()

        with pytest.raises(InactiveAccountError):
            promote_existing_admin(
                db,
                "inactive-bootstrap@example.com",
                "PROMOTE inactive-bootstrap@example.com",
            )
        db.expire_all()

        unchanged = db.get(User, user.id)
        session = db.scalar(select(AuthSession))
        assert unchanged is not None
        assert unchanged.role == UserRole.USER
        assert unchanged.is_active is False
        assert session is not None
        assert session.revoked_at is None


def test_bootstrap_promotes_existing_account_and_revokes_sessions(db_factory):
    with db_factory() as db:
        user = User(
            email="bootstrap@example.com",
            password_hash="unused",
            display_name="Bootstrap",
            is_active=True,
            role=UserRole.USER,
        )
        db.add(user)
        db.flush()
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash="b" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        db.commit()

        result = promote_existing_admin(
            db,
            "bootstrap@example.com",
            "PROMOTE bootstrap@example.com",
        )
        db.expire_all()

        assert result.already_admin is False
        assert result.previous_role == UserRole.USER
        assert result.role == UserRole.ADMIN
        assert db.get(User, user.id).role == UserRole.ADMIN
        session = db.scalar(select(AuthSession))
        assert session is not None
        assert session.revoked_at is not None


def test_bootstrap_already_admin_is_noop(db_factory):
    with db_factory() as db:
        user = User(
            email="already-admin@example.com",
            password_hash="unused",
            display_name="Already Admin",
            is_active=True,
            role=UserRole.ADMIN,
        )
        db.add(user)
        db.flush()
        db.add(
            AuthSession(
                user_id=user.id,
                token_hash="c" * 64,
                expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            )
        )
        db.commit()

        result = promote_existing_admin(
            db,
            "already-admin@example.com",
            "PROMOTE already-admin@example.com",
        )

        assert result.already_admin is True
        assert result.revoked_sessions == 0
        session = db.scalar(select(AuthSession))
        assert session is not None
        assert session.revoked_at is None


def test_bootstrap_rejects_unknown_account(db_factory):
    with db_factory() as db:
        with pytest.raises(UserNotFoundError):
            promote_existing_admin(
                db,
                "missing@example.com",
                "PROMOTE missing@example.com",
            )
