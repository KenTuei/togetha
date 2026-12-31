from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.security import hash_refresh_token, password_hasher
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.auth_session import AuthSession
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import UserLogin
from app.services.auth import InvalidCredentialsError, authenticate_user

TEST_EMAIL = "ken@example.com"
TEST_PASSWORD = "StrongPassword123"


@pytest.fixture
def db_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'auth-tests.db'}",
        connect_args={"timeout": 20},
    )

    @event.listens_for(engine, "connect")
    def disable_sqlite_implicit_transactions(connection, _record):
        connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def begin_immediate(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")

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
        SecretStr("test-only-secret-key-with-at-least-32-characters"),
    )

    def override_get_db():
        with db_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register(client: TestClient, email: str = TEST_EMAIL) -> dict:
    response = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": TEST_PASSWORD,
            "display_name": "Ken Tuei",
        },
    )
    assert response.status_code == 201
    return response.json()


def login(client: TestClient, email: str = TEST_EMAIL) -> dict:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    return response.json()


def test_registration_normalizes_email_and_returns_safe_profile(
    client: TestClient, db_factory
):
    response = client.post(
        "/api/auth/register",
        json={
            "email": "  Ken@Example.COM ",
            "password": TEST_PASSWORD,
            "display_name": "  Ken Tuei  ",
        },
    )

    assert response.status_code == 201
    user = response.json()
    assert user["email"] == TEST_EMAIL
    assert user["display_name"] == "Ken Tuei"
    assert user["is_active"] is True
    assert user["role"] == "user"
    assert "password_hash" not in user
    assert "password" not in user

    with db_factory() as db:
        stored_user = db.scalar(select(User).where(User.email == TEST_EMAIL))
        assert stored_user is not None
        assert stored_user.password_hash.startswith("$argon2id$")
        assert stored_user.role == UserRole.USER
        assert password_hasher.verify(stored_user.password_hash, TEST_PASSWORD)


@pytest.mark.parametrize("role_field", ["role", "is_admin"])
def test_registration_rejects_client_supplied_role_fields(
    client: TestClient,
    role_field: str,
):
    response = client.post(
        "/api/auth/register",
        json={
            "email": f"{role_field}@example.com",
            "password": TEST_PASSWORD,
            "display_name": "Role Attempt",
            role_field: "admin",
        },
    )

    assert response.status_code == 422


def test_duplicate_registration_returns_conflict(client: TestClient):
    register(client)

    response = client.post(
        "/api/auth/register",
        json={
            "email": " KEN@example.com ",
            "password": TEST_PASSWORD,
            "display_name": "Another Ken",
        },
    )

    assert response.status_code == 409


def test_registration_rejects_weak_password(client: TestClient):
    response = client.post(
        "/api/auth/register",
        json={
            "email": TEST_EMAIL,
            "password": "alllettersabcdefgh",
            "display_name": "Ken",
        },
    )

    assert response.status_code == 422


def test_login_issues_access_and_persistent_refresh_tokens(
    client: TestClient, db_factory
):
    register(client)

    tokens = login(client, "  Ken@Example.COM ")
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 900
    assert tokens["access_token"]
    assert tokens["refresh_token"]

    with db_factory() as db:
        session = db.scalar(select(AuthSession))
        assert session is not None
        assert session.token_hash == hash_refresh_token(tokens["refresh_token"])
        assert session.token_hash != tokens["refresh_token"]
        expires_at = session.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        assert expires_at > datetime.now(timezone.utc) + timedelta(days=29)


@pytest.mark.parametrize(
    ("email", "password"),
    [
        (TEST_EMAIL, "WrongPassword123"),
        ("unknown@example.com", TEST_PASSWORD),
    ],
)
def test_login_rejects_invalid_credentials_without_email_disclosure(
    client: TestClient, email: str, password: str
):
    register(client)
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."


def test_login_query_does_not_require_pending_role_column():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            """
            CREATE TABLE users (
                id UUID PRIMARY KEY,
                email VARCHAR(320) NOT NULL,
                password_hash VARCHAR(255) NOT NULL,
                is_active BOOLEAN NOT NULL
            )
            """
        )

    factory = sessionmaker(bind=engine)
    try:
        with factory() as db:
            with pytest.raises(InvalidCredentialsError):
                authenticate_user(
                    db,
                    UserLogin(
                        email="unknown@example.com",
                        password="DefinitelyWrong123",
                    ),
                )
    finally:
        engine.dispose()


def test_inactive_account_cannot_log_in(client: TestClient, db_factory):
    user = register(client)
    with db_factory() as db:
        stored_user = db.get(User, UUID(user["id"]))
        assert stored_user is not None
        stored_user.is_active = False
        db.commit()

    response = client.post(
        "/api/auth/login",
        json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
    )

    assert response.status_code == 401


def test_current_user_accepts_valid_token_and_rejects_missing_token(
    client: TestClient,
):
    register(client)
    tokens = login(client)

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert response.status_code == 200
    assert response.json()["email"] == TEST_EMAIL
    assert response.json()["role"] == "user"
    assert "password_hash" not in response.json()

    assert client.get("/api/auth/me").status_code == 401


def test_current_user_rejects_invalid_and_expired_access_tokens(
    client: TestClient,
):
    from app.core.security import create_access_token

    user = register(client)
    expired_token = create_access_token(
        UUID(user["id"]), expires_delta=timedelta(seconds=-1)
    )
    for token in ("not-a-jwt", expired_token):
        response = client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401


def test_current_user_rejects_inactive_accounts(client: TestClient, db_factory):
    user = register(client)
    tokens = login(client)
    with db_factory() as db:
        stored_user = db.get(User, UUID(user["id"]))
        assert stored_user is not None
        stored_user.is_active = False
        db.commit()

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )

    assert response.status_code == 401


def test_refresh_rotates_token_and_rejects_reuse(client: TestClient, db_factory):
    register(client)
    original = login(client)

    response = client.post(
        "/api/auth/refresh",
        json={"refresh_token": original["refresh_token"]},
    )
    assert response.status_code == 200
    rotated = response.json()
    assert rotated["refresh_token"] != original["refresh_token"]

    with db_factory() as db:
        sessions = {
            session.token_hash: session
            for session in db.scalars(select(AuthSession)).all()
        }
        original_session = sessions[hash_refresh_token(original["refresh_token"])]
        rotated_session = sessions[hash_refresh_token(rotated["refresh_token"])]
        assert original_session.revoked_at is not None
        assert rotated_session.revoked_at is None

    reused = client.post(
        "/api/auth/refresh",
        json={"refresh_token": original["refresh_token"]},
    )
    assert reused.status_code == 401
    assert reused.json()["detail"] == "Invalid or expired refresh token."


def test_refresh_reuse_revokes_other_active_sessions(
    client: TestClient, db_factory
):
    register(client)
    first_session = login(client)
    second_session = login(client)
    rotated = client.post(
        "/api/auth/refresh",
        json={"refresh_token": first_session["refresh_token"]},
    )
    assert rotated.status_code == 200

    replay = client.post(
        "/api/auth/refresh",
        json={"refresh_token": first_session["refresh_token"]},
    )
    assert replay.status_code == 401
    assert replay.json()["detail"] == "Invalid or expired refresh token."

    with db_factory() as db:
        sessions = db.scalars(select(AuthSession)).all()
        assert len(sessions) == 3
        assert all(session.revoked_at is not None for session in sessions)


def test_concurrent_refresh_attempts_allow_one_rotation_and_revoke_sessions(
    client: TestClient, db_factory
):
    register(client)
    tokens = login(client)
    barrier = Barrier(2)

    def refresh_same_token():
        barrier.wait(timeout=10)
        return client.post(
            "/api/auth/refresh",
            json={"refresh_token": tokens["refresh_token"]},
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: refresh_same_token(), range(2)))

    assert sorted(response.status_code for response in responses) == [200, 401]
    invalid_response = next(response for response in responses if response.status_code == 401)
    assert invalid_response.json()["detail"] == "Invalid or expired refresh token."

    with db_factory() as db:
        sessions = db.scalars(select(AuthSession)).all()
        assert len(sessions) == 2
        assert all(session.revoked_at is not None for session in sessions)


def test_expired_refresh_token_is_rejected(client: TestClient, db_factory):
    register(client)
    tokens = login(client)
    with db_factory() as db:
        session = db.scalar(select(AuthSession))
        assert session is not None
        session.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    response = client.post(
        "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert response.status_code == 401


def test_logout_revokes_refresh_token(client: TestClient):
    register(client)
    tokens = login(client)

    response = client.post(
        "/api/auth/logout", json={"refresh_token": tokens["refresh_token"]}
    )
    assert response.status_code == 200
    assert "access tokens remain valid until they expire" in response.json()["message"]

    refresh_response = client.post(
        "/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refresh_response.status_code == 401
