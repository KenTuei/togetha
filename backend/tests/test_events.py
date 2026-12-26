import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.enums import EventStatus
from app.models.event import Event
from app.schemas.events import EventUpdate
from app.services.events import (
    _is_duplicate_collaborator_error,
    update_event,
)

TEST_PASSWORD = "StrongPassword123"


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(
        settings,
        "jwt_secret_key",
        SecretStr("event-tests-secret-key-with-at-least-32-characters"),
    )

    def override_get_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def create_user(client: TestClient, email: str) -> tuple[dict, dict[str, str]]:
    registration = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": TEST_PASSWORD,
            "display_name": email.split("@")[0],
        },
    )
    assert registration.status_code == 201
    user = registration.json()

    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert login.status_code == 200
    return user, {"Authorization": f"Bearer {login.json()['access_token']}"}


def event_payload() -> dict:
    return {
        "title": "Weekend Picnic",
        "description": "Bring something to share.",
        "visibility": "private",
        "starts_at": "2027-06-14T09:00:00+03:00",
        "ends_at": "2027-06-14T13:00:00+03:00",
        "timezone": "Africa/Nairobi",
        "all_day": False,
        "capacity": 12,
        "location_name": "Karura Forest",
        "location_address": "Nairobi, Kenya",
        "latitude": -1.2182,
        "longitude": 36.8219,
    }


def create_event(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.post("/api/events", headers=headers, json=event_payload())
    assert response.status_code == 201
    return response.json()


def test_create_event_defaults_to_draft_and_returns_safe_fields(client: TestClient):
    _, headers = create_user(client, "owner@example.com")

    response = client.post("/api/events", headers=headers, json=event_payload())

    assert response.status_code == 201
    event = response.json()
    assert event["title"] == "Weekend Picnic"
    assert event["status"] == "draft"
    assert event["visibility"] == "private"
    assert event["timezone"] == "Africa/Nairobi"
    assert event["capacity"] == 12
    assert event["latitude"] == -1.2182
    assert "owner_id" not in event
    assert "collaborators" not in event


@pytest.mark.parametrize(
    "changes",
    [
        {"ends_at": "2027-06-14T08:59:00+03:00"},
        {"starts_at": "2027-06-14T09:00:00"},
        {"timezone": "Mars/Olympus_Mons"},
        {"capacity": 0},
        {"latitude": None},
        {"latitude": 91},
        {"visibility": "public"},
    ],
)
def test_create_event_rejects_invalid_details(
    client: TestClient, changes: dict
):
    _, headers = create_user(client, "owner@example.com")
    payload = event_payload()
    payload.update(changes)

    response = client.post("/api/events", headers=headers, json=payload)

    assert response.status_code == 422


def test_event_description_has_a_maximum_length(client: TestClient):
    _, headers = create_user(client, "owner@example.com")
    payload = event_payload()
    payload["description"] = "x" * 10_001

    response = client.post("/api/events", headers=headers, json=payload)

    assert response.status_code == 422
    event = create_event(client, headers)
    update = client.patch(
        f"/api/events/{event['id']}",
        headers=headers,
        json={"description": "x" * 10_001},
    )
    assert update.status_code == 422


def test_list_and_read_events_are_limited_to_owner_and_coorganizer(
    client: TestClient,
):
    _, owner_headers = create_user(client, "owner@example.com")
    collaborator, collaborator_headers = create_user(
        client, "collaborator@example.com"
    )
    _, outsider_headers = create_user(client, "outsider@example.com")
    event = create_event(client, owner_headers)

    appointment = client.put(
        f"/api/events/{event['id']}/collaborators/{collaborator['id']}",
        headers=owner_headers,
    )
    assert appointment.status_code == 200

    collaborator_list = client.get("/api/events", headers=collaborator_headers)
    assert [item["id"] for item in collaborator_list.json()] == [event["id"]]
    assert (
        client.get(
            f"/api/events/{event['id']}", headers=collaborator_headers
        ).status_code
        == 200
    )

    assert client.get("/api/events", headers=outsider_headers).json() == []
    assert (
        client.get(f"/api/events/{event['id']}", headers=outsider_headers).status_code
        == 404
    )
    assert client.get("/api/events").status_code == 401


def test_owner_and_coorganizer_can_patch_but_outsider_cannot(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    collaborator, collaborator_headers = create_user(
        client, "collaborator@example.com"
    )
    _, outsider_headers = create_user(client, "outsider@example.com")
    event = create_event(client, owner_headers)
    client.put(
        f"/api/events/{event['id']}/collaborators/{collaborator['id']}",
        headers=owner_headers,
    )

    owner_update = client.patch(
        f"/api/events/{event['id']}",
        headers=owner_headers,
        json={"title": "Updated picnic", "visibility": "link_only"},
    )
    assert owner_update.status_code == 200
    assert owner_update.json()["title"] == "Updated picnic"
    assert owner_update.json()["visibility"] == "link_only"

    collaborator_update = client.patch(
        f"/api/events/{event['id']}",
        headers=collaborator_headers,
        json={"description": "Updated details"},
    )
    assert collaborator_update.status_code == 200
    assert collaborator_update.json()["description"] == "Updated details"

    unauthorized = client.patch(
        f"/api/events/{event['id']}",
        headers=outsider_headers,
        json={"title": "Private details"},
    )
    assert unauthorized.status_code == 404

    invalid_range = client.patch(
        f"/api/events/{event['id']}",
        headers=owner_headers,
        json={"starts_at": "2027-06-14T14:00:00+03:00"},
    )
    assert invalid_range.status_code == 422


def test_only_owner_can_appoint_or_remove_coorganizers(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    _, collaborator_headers = create_user(
        client, "collaborator@example.com"
    )
    additional_user, _ = create_user(client, "additional@example.com")
    event = create_event(client, owner_headers)
    collaborator_path = (
        f"/api/events/{event['id']}/collaborators/{additional_user['id']}"
    )

    assert (
        client.put(collaborator_path, headers=collaborator_headers).status_code
        == 404
    )
    assert (
        client.delete(collaborator_path, headers=collaborator_headers).status_code
        == 404
    )

    added = client.put(collaborator_path, headers=owner_headers)
    assert added.status_code == 200
    assert added.json() == {
        "user_id": additional_user["id"],
        "display_name": "additional",
    }
    assert client.delete(collaborator_path, headers=owner_headers).status_code == 204


def test_duplicate_collaborator_appointment_is_idempotent(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    collaborator, _ = create_user(client, "collaborator@example.com")
    event = create_event(client, owner_headers)
    collaborator_path = (
        f"/api/events/{event['id']}/collaborators/{collaborator['id']}"
    )

    first = client.put(collaborator_path, headers=owner_headers)
    second = client.put(collaborator_path, headers=owner_headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()


def test_coorganizer_cannot_publish_cancel_or_manage_collaborators(
    client: TestClient,
):
    _, owner_headers = create_user(client, "owner@example.com")
    collaborator, collaborator_headers = create_user(
        client, "collaborator@example.com"
    )
    additional, _ = create_user(client, "additional@example.com")
    event = create_event(client, owner_headers)
    collaborator_path = (
        f"/api/events/{event['id']}/collaborators/{additional['id']}"
    )
    client.put(
        f"/api/events/{event['id']}/collaborators/{collaborator['id']}",
        headers=owner_headers,
    )

    assert (
        client.post(
            f"/api/events/{event['id']}/publish",
            headers=collaborator_headers,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/events/{event['id']}/cancel",
            headers=collaborator_headers,
        ).status_code
        == 404
    )
    assert client.put(collaborator_path, headers=collaborator_headers).status_code == 404
    assert (
        client.delete(collaborator_path, headers=collaborator_headers).status_code
        == 404
    )
    assert (
        client.get(f"/api/events/{event['id']}", headers=owner_headers).json()[
            "status"
        ]
        == "draft"
    )

    assert (
        client.post(
            f"/api/events/{event['id']}/publish", headers=owner_headers
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/events/{event['id']}/cancel", headers=owner_headers
        ).status_code
        == 200
    )


def test_cancelled_event_rejects_new_collaborators(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    collaborator, _ = create_user(client, "collaborator@example.com")
    event = create_event(client, owner_headers)
    assert (
        client.post(
            f"/api/events/{event['id']}/cancel", headers=owner_headers
        ).status_code
        == 200
    )

    response = client.put(
        f"/api/events/{event['id']}/collaborators/{collaborator['id']}",
        headers=owner_headers,
    )

    assert response.status_code == 409


def test_event_update_requests_postgresql_row_lock_before_mutation():
    owner_id = uuid4()
    event = Event(
        id=uuid4(),
        owner_id=owner_id,
        title="Before",
        status=EventStatus.DRAFT,
        starts_at=datetime(2027, 6, 14, 6, tzinfo=timezone.utc),
        ends_at=datetime(2027, 6, 14, 10, tzinfo=timezone.utc),
    )

    class RecordingSession:
        statement = None

        def scalar(self, statement):
            self.statement = statement
            return event

        def commit(self):
            pass

        def refresh(self, instance):
            pass

    session = RecordingSession()
    update_event(session, event.id, owner_id, EventUpdate(title="After"))

    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE OF events" in sql
    assert event.title == "After"
    assert session.statement._for_update_arg is not None


def test_only_expected_duplicate_collaborator_integrity_error_is_idempotent():
    duplicate = IntegrityError(
        "insert",
        {},
        sqlite3.IntegrityError(
            "UNIQUE constraint failed: event_collaborators.event_id, "
            "event_collaborators.user_id"
        ),
    )
    unrelated = IntegrityError(
        "insert", {}, sqlite3.IntegrityError("FOREIGN KEY constraint failed")
    )

    assert _is_duplicate_collaborator_error(duplicate)
    assert not _is_duplicate_collaborator_error(unrelated)


def test_publish_and_cancel_lifecycle(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    event = create_event(client, owner_headers)

    published = client.post(
        f"/api/events/{event['id']}/publish", headers=owner_headers
    )
    assert published.status_code == 200
    assert published.json()["status"] == "published"
    assert published.json()["published_at"] is not None
    assert (
        client.post(
            f"/api/events/{event['id']}/publish", headers=owner_headers
        ).status_code
        == 409
    )

    cancelled = client.post(
        f"/api/events/{event['id']}/cancel", headers=owner_headers
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancelled_at"] is not None
    assert (
        client.patch(
            f"/api/events/{event['id']}",
            headers=owner_headers,
            json={"title": "Cannot update"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/events/{event['id']}/publish", headers=owner_headers
        ).status_code
        == 409
    )
