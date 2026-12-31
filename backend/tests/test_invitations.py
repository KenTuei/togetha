from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import hash_secure_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.enums import EventStatus, RSVPStatus
from app.models.event import Event
from app.models.invitation import EventShareLink, Invitation
from app.models.rsvp import RSVP
from app.services.invitations import _lock_event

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
        SecretStr("invitation-tests-secret-key-at-least-32-characters"),
    )

    def override_get_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        test_client.app.state.test_session_factory = factory
        yield test_client
    app.dependency_overrides.clear()
    del app.state.test_session_factory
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


def event_payload(capacity: int | None = 12) -> dict:
    return {
        "title": "Weekend Picnic",
        "description": "Bring something to share.",
        "starts_at": "2027-06-14T09:00:00+03:00",
        "ends_at": "2027-06-14T13:00:00+03:00",
        "timezone": "Africa/Nairobi",
        "capacity": capacity,
    }


def create_event(
    client: TestClient,
    headers: dict[str, str],
    *,
    visibility: str = "private",
    capacity: int | None = 12,
) -> dict:
    payload = event_payload(capacity)
    payload["visibility"] = visibility
    response = client.post("/api/events", headers=headers, json=payload)
    assert response.status_code == 201
    return response.json()


def publish_event(
    client: TestClient, headers: dict[str, str], event_id: str
) -> None:
    response = client.post(
        f"/api/events/{event_id}/publish", headers=headers
    )
    assert response.status_code == 200


def create_invitation(
    client: TestClient,
    headers: dict[str, str],
    event_id: str,
    payload: dict,
) -> dict:
    response = client.post(
        f"/api/events/{event_id}/invitations",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 201
    return response.json()


def create_share_link(
    client: TestClient, headers: dict[str, str], event_id: str
) -> dict:
    response = client.post(
        f"/api/events/{event_id}/share-links",
        headers=headers,
        json={},
    )
    assert response.status_code == 201
    return response.json()


def test_guest_invitation_token_hash_revocation_and_rsvp_update(
    client: TestClient,
):
    _, owner_headers = create_user(client, "owner@example.com")
    event = create_event(client, owner_headers)
    publish_event(client, owner_headers, event["id"])
    invitation = create_invitation(
        client,
        owner_headers,
        event["id"],
        {"guest_name": " Guest One ", "guest_email": "GUEST@EXAMPLE.COM"},
    )
    token = invitation["token"]

    assert "token_hash" not in invitation
    assert (
        client.post("/api/invitations/access", json={"token": token}).status_code
        == 200
    )
    duplicate = client.post(
        f"/api/events/{event['id']}/invitations",
        headers=owner_headers,
        json={"guest_name": "guest one", "guest_email": "guest@example.com"},
    )
    assert duplicate.status_code == 409

    response = client.post(
        "/api/invitations/respond",
        json={"token": token, "status": "going"},
    )
    assert response.status_code == 200
    rsvp = response.json()
    assert rsvp["status"] == "going"
    access_token = rsvp["guest_access_token"]
    assert "access_token_hash" not in rsvp

    updated = client.put(
        "/api/guest-rsvps/respond",
        json={"token": access_token, "status": "declined"},
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "declined"

    with client.app.state.test_session_factory() as db:
        stored_invitation = db.scalar(
            select(Invitation).where(Invitation.id == UUID(invitation["id"]))
        )
        stored_rsvp = db.scalar(
            select(RSVP).where(RSVP.event_id == UUID(event["id"]))
        )
        assert stored_invitation.token_hash == hash_secure_token(token)
        assert stored_invitation.token_hash != token
        assert stored_rsvp.access_token_hash == hash_secure_token(access_token)
        assert stored_rsvp.status == RSVPStatus.CANT_MAKE_IT

    revoked = client.delete(
        f"/api/events/{event['id']}/invitations/{invitation['id']}",
        headers=owner_headers,
    )
    assert revoked.status_code == 204
    assert (
        client.post("/api/invitations/access", json={"token": token}).status_code
        == 404
    )
    assert (
        client.put(
            "/api/guest-rsvps/respond",
            json={"token": access_token, "status": "going"},
        ).status_code
        == 404
    )


def test_identical_share_link_guest_details_create_separate_rsvps(
    client: TestClient,
):
    _, owner_headers = create_user(client, "owner@example.com")
    event = create_event(
        client, owner_headers, visibility="link_only", capacity=4
    )
    publish_event(client, owner_headers, event["id"])
    link = create_share_link(client, owner_headers, event["id"])
    guest_payload = {
        "token": link["token"],
        "status": "going",
        "guest_name": "Same Guest",
        "guest_email": "same@example.com",
    }

    first = client.post("/api/share-links/respond", json=guest_payload)
    second = client.post("/api/share-links/respond", json=guest_payload)

    assert first.status_code == second.status_code == 200
    first_rsvp = first.json()
    second_rsvp = second.json()
    assert first_rsvp["id"] != second_rsvp["id"]
    assert first_rsvp["guest_access_token"] != second_rsvp["guest_access_token"]

    first_update = client.put(
        "/api/guest-rsvps/respond",
        json={
            "token": first_rsvp["guest_access_token"],
            "status": "declined",
        },
    )
    assert first_update.status_code == 200
    assert first_update.json()["id"] == first_rsvp["id"]

    with client.app.state.test_session_factory() as db:
        rows = list(
            db.scalars(
                select(RSVP)
                .where(RSVP.event_id == UUID(event["id"]))
                .order_by(RSVP.created_at, RSVP.id)
            ).all()
        )
        by_id = {str(row.id): row for row in rows}
        assert by_id[first_rsvp["id"]].status == RSVPStatus.CANT_MAKE_IT
        assert by_id[second_rsvp["id"]].status == RSVPStatus.GOING


def test_registered_invitation_and_rsvp_updates(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    invitee, invitee_headers = create_user(client, "invitee@example.com")
    event = create_event(client, owner_headers)
    publish_event(client, owner_headers, event["id"])
    invitation = create_invitation(
        client,
        owner_headers,
        event["id"],
        {"invitee_user_id": invitee["id"]},
    )

    response = client.put(
        f"/api/events/{event['id']}/rsvp",
        headers=invitee_headers,
        json={"status": "maybe"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "maybe"
    assert response.json()["guest_access_token"] is None

    by_invitation = client.post(
        "/api/invitations/respond",
        json={"token": invitation["token"], "status": "declined"},
    )
    assert by_invitation.status_code == 200
    assert by_invitation.json()["status"] == "declined"

    duplicate = client.post(
        f"/api/events/{event['id']}/invitations",
        headers=owner_headers,
        json={"invitee_user_id": invitee["id"]},
    )
    assert duplicate.status_code == 409

    with client.app.state.test_session_factory() as db:
        stored = db.scalar(
            select(RSVP).where(
                RSVP.event_id == UUID(event["id"]),
                RSVP.user_id == UUID(invitee["id"]),
            )
        )
        assert stored.status == RSVPStatus.CANT_MAKE_IT


def test_event_rsvps_include_owner_coorganizer_and_anonymous_guests(
    client: TestClient,
):
    owner, owner_headers = create_user(client, "owner@example.com")
    coorganizer, coorganizer_headers = create_user(
        client, "coorganizer@example.com"
    )
    invitee, invitee_headers = create_user(client, "invitee@example.com")
    _, outsider_headers = create_user(client, "outsider@example.com")

    event = create_event(
        client,
        owner_headers,
        visibility="link_only",
        capacity=10,
    )
    client.put(
        f"/api/events/{event['id']}/collaborators/{coorganizer['id']}",
        headers=owner_headers,
    )
    publish_event(client, owner_headers, event["id"])

    link = create_share_link(client, owner_headers, event["id"])
    guest_response = client.post(
        "/api/share-links/respond",
        json={
            "token": link["token"],
            "status": "going",
            "guest_name": "Bobby",
            "guest_email": "bobby@example.com",
        },
    )
    assert guest_response.status_code == 200

    invitation = create_invitation(
        client,
        owner_headers,
        event["id"],
        {"invitee_user_id": invitee["id"]},
    )
    invitation_response = client.post(
        "/api/invitations/respond",
        json={"token": invitation["token"], "status": "maybe"},
        headers=invitee_headers,
    )
    assert invitation_response.status_code == 200

    owner_list = client.get(
        f"/api/events/{event['id']}/rsvps",
        headers=owner_headers,
    )
    coorganizer_list = client.get(
        f"/api/events/{event['id']}/rsvps",
        headers=coorganizer_headers,
    )
    outsider_list = client.get(
        f"/api/events/{event['id']}/rsvps",
        headers=outsider_headers,
    )

    assert owner_list.status_code == 200
    assert coorganizer_list.status_code == 200
    assert outsider_list.status_code == 404

    owner_rows = owner_list.json()
    assert len(owner_rows) == 2
    guest_row = next(row for row in owner_rows if row["guest_name"] == "Bobby")
    assert guest_row["status"] == "going"
    assert guest_row["guest_email"] == "bobby@example.com"
    assert guest_row["registered_user_id"] is None
    assert guest_row["registered_user_display_name"] is None

    registered_row = next(
        row
        for row in owner_rows
        if row["registered_user_id"] == invitee["id"]
    )
    assert registered_row["status"] == "maybe"
    assert registered_row["registered_user_display_name"] == invitee["display_name"]
    assert registered_row["guest_name"] is None
    assert registered_row["guest_email"] is None
    assert "id" in registered_row
    assert "responded_at" in registered_row
    assert "created_at" in registered_row
    assert "updated_at" in registered_row


def test_share_links_require_link_only_and_can_be_disabled(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    coorganizer, coorganizer_headers = create_user(
        client, "coorganizer@example.com"
    )
    private_event = create_event(client, owner_headers)
    private_link = client.post(
        f"/api/events/{private_event['id']}/share-links",
        headers=owner_headers,
        json={},
    )
    assert private_link.status_code == 409

    event = create_event(client, owner_headers, visibility="link_only")
    client.put(
        f"/api/events/{event['id']}/collaborators/{coorganizer['id']}",
        headers=owner_headers,
    )
    publish_event(client, owner_headers, event["id"])
    link = create_share_link(client, coorganizer_headers, event["id"])
    assert "token_hash" not in link
    assert (
        client.post(
            "/api/share-links/access", json={"token": link["token"]}
        ).status_code
        == 200
    )

    guest_rsvp = client.post(
        "/api/share-links/respond",
        json={
            "token": link["token"],
            "status": "going",
            "guest_name": "Guest Two",
        },
    )
    assert guest_rsvp.status_code == 200
    assert guest_rsvp.json()["guest_access_token"]

    made_private = client.patch(
        f"/api/events/{event['id']}",
        headers=owner_headers,
        json={"visibility": "private"},
    )
    assert made_private.status_code == 200
    assert (
        client.post(
            "/api/share-links/access", json={"token": link["token"]}
        ).status_code
        == 404
    )
    restored = client.patch(
        f"/api/events/{event['id']}",
        headers=owner_headers,
        json={"visibility": "link_only"},
    )
    assert restored.status_code == 200

    disabled = client.delete(
        f"/api/events/{event['id']}/share-links/{link['id']}",
        headers=coorganizer_headers,
    )
    assert disabled.status_code == 204
    assert (
        client.post(
            "/api/share-links/access", json={"token": link["token"]}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/share-links/respond",
            json={
                "token": link["token"],
                "status": "going",
                "guest_name": "Guest Three",
            },
        ).status_code
        == 404
    )


def test_coorganizers_can_invite_but_outsiders_cannot(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    coorganizer, coorganizer_headers = create_user(
        client, "coorganizer@example.com"
    )
    _, outsider_headers = create_user(client, "outsider@example.com")
    event = create_event(client, owner_headers)
    client.put(
        f"/api/events/{event['id']}/collaborators/{coorganizer['id']}",
        headers=owner_headers,
    )

    invitation = client.post(
        f"/api/events/{event['id']}/invitations",
        headers=coorganizer_headers,
        json={"guest_name": "Guest"},
    )
    assert invitation.status_code == 201

    outsider_create = client.post(
        f"/api/events/{event['id']}/invitations",
        headers=outsider_headers,
        json={"guest_name": "Another Guest"},
    )
    outsider_revoke = client.delete(
        f"/api/events/{event['id']}/invitations/{invitation.json()['id']}",
        headers=outsider_headers,
    )
    assert outsider_create.status_code == 404
    assert outsider_revoke.status_code == 404

    owner_revoke = client.delete(
        f"/api/events/{event['id']}/invitations/{invitation.json()['id']}",
        headers=owner_headers,
    )
    assert owner_revoke.status_code == 204


def test_capacity_counts_only_going_and_prevents_duplicate_guest_rsvps(
    client: TestClient,
):
    _, owner_headers = create_user(client, "owner@example.com")
    event = create_event(
        client, owner_headers, visibility="link_only", capacity=1
    )
    publish_event(client, owner_headers, event["id"])
    link = create_share_link(client, owner_headers, event["id"])

    maybe = client.post(
        "/api/share-links/respond",
        json={
            "token": link["token"],
            "status": "maybe",
            "guest_name": "Maybe Guest",
        },
    )
    assert maybe.status_code == 200

    going = client.post(
        "/api/share-links/respond",
        json={
            "token": link["token"],
            "status": "going",
            "guest_name": "Going Guest",
        },
    )
    assert going.status_code == 200

    full = client.post(
        "/api/share-links/respond",
        json={
            "token": link["token"],
            "status": "going",
            "guest_name": "Third Guest",
        },
    )
    assert full.status_code == 409

    second_guest_response = client.post(
        "/api/share-links/respond",
        json={
            "token": link["token"],
            "status": "declined",
            "guest_name": "Maybe Guest",
        },
    )
    assert second_guest_response.status_code == 200
    assert second_guest_response.json()["id"] != maybe.json()["id"]
    assert second_guest_response.json()["status"] == "declined"

    maybe_token = maybe.json()["guest_access_token"]
    now_going = client.put(
        "/api/guest-rsvps/respond",
        json={"token": maybe_token, "status": "going"},
    )
    assert now_going.status_code == 409

    with client.app.state.test_session_factory() as db:
        count = db.scalar(
            select(RSVP.id).where(
                RSVP.event_id == UUID(event["id"]),
                RSVP.status == RSVPStatus.GOING,
            )
        )
        assert count is not None
        assert (
            db.scalar(
                select(RSVP.id)
                .where(
                    RSVP.event_id == UUID(event["id"]),
                    RSVP.status == RSVPStatus.GOING,
                )
                .offset(1)
            )
            is None
        )


def test_revoking_guest_invitation_invalidates_token_and_frees_capacity(
        client: TestClient,
):
        _, owner_headers = create_user(client, "owner@example.com")
        event = create_event(client, owner_headers, capacity=1)
        publish_event(client, owner_headers, event["id"])
        first_invitation = create_invitation(
            client,
            owner_headers,
            event["id"],
            {"guest_name": "First Guest"},
        )
        second_invitation = create_invitation(
            client,
            owner_headers,
            event["id"],
            {"guest_name": "Second Guest"},
        )

        first_rsvp = client.post(
            "/api/invitations/respond",
            json={"token": first_invitation["token"], "status": "going"},
        )
        assert first_rsvp.status_code == 200
        guest_token = first_rsvp.json()["guest_access_token"]
        first_rsvp_id = first_rsvp.json()["id"]

        revoked = client.delete(
            f"/api/events/{event['id']}/invitations/{first_invitation['id']}",
            headers=owner_headers,
        )
        assert revoked.status_code == 204
        assert (
            client.put(
                "/api/guest-rsvps/respond",
                json={"token": guest_token, "status": "declined"},
            ).status_code
            == 404
        )
        second_rsvp = client.post(
            "/api/invitations/respond",
            json={"token": second_invitation["token"], "status": "going"},
        )
        assert second_rsvp.status_code == 200
        assert second_rsvp.json()["id"] != first_rsvp_id

        with client.app.state.test_session_factory() as db:
            stored_rsvp = db.get(RSVP, UUID(first_rsvp_id))
            stored_invitation = db.get(Invitation, UUID(first_invitation["id"]))
            assert stored_rsvp is not None
            assert stored_rsvp.status == RSVPStatus.GOING
            assert stored_rsvp.access_token_hash != hash_secure_token(guest_token)
            assert stored_invitation.revoked_at is not None
            assert db.scalar(
                select(RSVP.id).where(
                    RSVP.event_id == UUID(event["id"]),
                    RSVP.status == RSVPStatus.GOING,
                    RSVP.invitation_id.is_(None)
                    | RSVP.invitation_id.in_(
                        select(Invitation.id).where(Invitation.revoked_at.is_(None))
                    ),
                )
            ) is not None


def test_revoking_registered_invitation_blocks_rsvp_changes(client: TestClient):
        _, owner_headers = create_user(client, "owner@example.com")
        invitee, invitee_headers = create_user(client, "invitee@example.com")
        event = create_event(client, owner_headers, capacity=1)
        publish_event(client, owner_headers, event["id"])
        invitation = create_invitation(
            client,
            owner_headers,
            event["id"],
            {"invitee_user_id": invitee["id"]},
        )

        rsvp = client.put(
            f"/api/events/{event['id']}/rsvp",
            headers=invitee_headers,
            json={"status": "going"},
        )
        assert rsvp.status_code == 200

        revoked = client.delete(
            f"/api/events/{event['id']}/invitations/{invitation['id']}",
            headers=owner_headers,
        )
        assert revoked.status_code == 204
        blocked_update = client.put(
            f"/api/events/{event['id']}/rsvp",
            headers=invitee_headers,
            json={"status": "declined"},
        )
        assert blocked_update.status_code == 404

        with client.app.state.test_session_factory() as db:
            stored_rsvp = db.get(RSVP, UUID(rsvp.json()["id"]))
            assert stored_rsvp is not None
            assert stored_rsvp.status == RSVPStatus.GOING


def test_expired_invitation_share_link_and_invalid_tokens_are_rejected(
    client: TestClient,
):
    _, owner_headers = create_user(client, "owner@example.com")
    private_event = create_event(client, owner_headers)
    publish_event(client, owner_headers, private_event["id"])
    invitation = create_invitation(
        client,
        owner_headers,
        private_event["id"],
        {"guest_name": "Expired Guest"},
    )
    link_event = create_event(client, owner_headers, visibility="link_only")
    publish_event(client, owner_headers, link_event["id"])
    share_link = create_share_link(client, owner_headers, link_event["id"])

    with client.app.state.test_session_factory() as db:
        stored_invitation = db.get(Invitation, UUID(invitation["id"]))
        stored_link = db.get(EventShareLink, UUID(share_link["id"]))
        expired_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        stored_invitation.expires_at = expired_at
        stored_link.expires_at = expired_at
        db.commit()

    assert (
        client.post(
            "/api/invitations/access",
            json={"token": invitation["token"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/share-links/access",
            json={"token": share_link["token"]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/invitations/access",
            json={"token": "x" * 43},
        ).status_code
        == 404
    )
    assert (
        client.put(
            "/api/guest-rsvps/respond",
            json={"token": "x" * 43, "status": "going"},
        ).status_code
        == 404
    )


def test_rsvp_capacity_operations_use_postgresql_event_row_lock():
    event_id = UUID("a457233e-dcf7-4c73-8588-9d8b63bd9f7a")

    class RecordingSession:
        statement = None

        def scalar(self, statement):
            self.statement = statement
            return Event(
                id=event_id,
                owner_id=UUID("008486b2-7b6e-4580-ac9f-d8ccfedbd22a"),
                title="Locked event",
                status=EventStatus.PUBLISHED,
                starts_at=datetime(2027, 6, 14, 6, tzinfo=timezone.utc),
                ends_at=datetime(2027, 6, 14, 10, tzinfo=timezone.utc),
            )

    session = RecordingSession()
    _lock_event(session, event_id)

    sql = str(session.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE OF events" in sql
