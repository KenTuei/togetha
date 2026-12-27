"""SQLite tests cover behavior but not PostgreSQL row-level locking or SKIP LOCKED."""

from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.dialects import postgresql

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.enums import NotificationType, RSVPStatus
from app.models.event import EventReminder
from app.models.invitation import Invitation
from app.models.notification import Notification
from app.models.rsvp import RSVP, UserEventReminder
from app.services.notifications import create_notification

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
        SecretStr("notifications-tests-secret-key-at-least-32-characters"),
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


def create_event(
    client: TestClient,
    headers: dict[str, str],
    *,
    start: datetime | None = None,
) -> dict:
    starts_at = start or datetime.now(timezone.utc) + timedelta(days=2)
    response = client.post(
        "/api/events",
        headers=headers,
        json={
            "title": "Community picnic",
            "starts_at": starts_at.isoformat(),
            "ends_at": (starts_at + timedelta(hours=3)).isoformat(),
            "timezone": "America/New_York",
        },
    )
    assert response.status_code == 201
    return response.json()


def publish_event(client: TestClient, headers: dict[str, str], event_id: str) -> None:
    response = client.post(
        f"/api/events/{event_id}/publish",
        headers=headers,
    )
    assert response.status_code == 200


def add_registered_invitee(
    client: TestClient,
    event_id: str,
    owner_headers: dict[str, str],
    invitee: dict,
) -> dict:
    response = client.post(
        f"/api/events/{event_id}/invitations",
        headers=owner_headers,
        json={"invitee_user_id": invitee["id"]},
    )
    assert response.status_code == 201
    return response.json()


def respond_as(
    client: TestClient,
    event_id: str,
    headers: dict[str, str],
    status: str,
) -> None:
    response = client.put(
        f"/api/events/{event_id}/rsvp",
        headers=headers,
        json={"status": status},
    )
    assert response.status_code == 200


def test_notification_listing_read_count_and_ownership(client: TestClient):
    owner, owner_headers = create_user(client, "owner@example.com")
    invitee, invitee_headers = create_user(client, "invitee@example.com")
    event = create_event(client, owner_headers)
    publish_event(client, owner_headers, event["id"])
    add_registered_invitee(client, event["id"], owner_headers, invitee)

    page = client.get("/api/notifications?limit=1", headers=invitee_headers)
    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert len(page.json()["items"]) == 1
    notification_id = page.json()["items"][0]["id"]

    assert client.get("/api/notifications").status_code == 401
    assert client.get(
        "/api/notifications/unread-count", headers=invitee_headers
    ).json() == {"count": 1}
    assert (
        client.patch(
            f"/api/notifications/{notification_id}/read",
            headers=owner_headers,
        ).status_code
        == 404
    )

    marked = client.patch(
        f"/api/notifications/{notification_id}/read",
        headers=invitee_headers,
    )
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None
    assert client.get(
        "/api/notifications/unread-count", headers=invitee_headers
    ).json() == {"count": 0}
    another_invitee, another_invitee_headers = create_user(
        client, "another-invitee@example.com"
    )
    another_event = create_event(client, owner_headers)
    publish_event(client, owner_headers, another_event["id"])
    add_registered_invitee(
        client, another_event["id"], owner_headers, another_invitee
    )
    assert client.post(
        "/api/notifications/read-all", headers=another_invitee_headers
    ).json() == {"updated_count": 1}
    assert client.get(
        "/api/notifications", headers=owner_headers
    ).json()["total"] == 0


def test_notification_triggers_are_idempotent_and_exclude_actor(client: TestClient):
    owner, owner_headers = create_user(client, "owner@example.com")
    invitee, invitee_headers = create_user(client, "invitee@example.com")
    event = create_event(client, owner_headers)
    publish_event(client, owner_headers, event["id"])
    invitation = add_registered_invitee(
        client, event["id"], owner_headers, invitee
    )
    assert invitation["invitee_user_id"] == invitee["id"]

    duplicate_invitation = client.post(
        f"/api/events/{event['id']}/invitations",
        headers=owner_headers,
        json={"invitee_user_id": invitee["id"]},
    )
    assert duplicate_invitation.status_code == 409
    assert client.get(
        "/api/notifications", headers=invitee_headers
    ).json()["total"] == 1
    assert client.get("/api/notifications", headers=owner_headers).json()["total"] == 0

    rsvp_path = f"/api/events/{event['id']}/rsvp"
    first_rsvp = client.put(
        rsvp_path, headers=invitee_headers, json={"status": "going"}
    )
    repeated_rsvp = client.put(
        rsvp_path, headers=invitee_headers, json={"status": "going"}
    )
    assert first_rsvp.status_code == repeated_rsvp.status_code == 200
    assert client.get("/api/notifications", headers=owner_headers).json()["total"] == 1

    changed_rsvp = client.put(
        rsvp_path, headers=invitee_headers, json={"status": "maybe"}
    )
    assert changed_rsvp.status_code == 200
    assert client.get("/api/notifications", headers=owner_headers).json()["total"] == 2

    update_path = f"/api/events/{event['id']}"
    assert client.patch(
        update_path, headers=owner_headers, json={"title": "Updated picnic"}
    ).status_code == 200
    assert client.patch(
        update_path, headers=owner_headers, json={"title": "Updated picnic"}
    ).status_code == 200
    invitee_notifications = client.get(
        "/api/notifications", headers=invitee_headers
    ).json()
    assert invitee_notifications["total"] == 2
    assert any(
        item["notification_type"] == "event_update"
        for item in invitee_notifications["items"]
    )

    cancelled = client.post(
        f"/api/events/{event['id']}/cancel", headers=owner_headers
    )
    assert cancelled.status_code == 200
    assert client.post(
        f"/api/events/{event['id']}/cancel", headers=owner_headers
    ).status_code == 409
    assert client.get(
        "/api/notifications", headers=invitee_headers
    ).json()["total"] == 3
    assert client.get("/api/notifications", headers=owner_headers).json()["total"] == 2


def test_share_link_rsvp_retry_key_deduplicates_notifications(client: TestClient):
    owner, owner_headers = create_user(client, "owner@example.com")
    event = create_event(client, owner_headers)
    assert client.patch(
        f"/api/events/{event['id']}",
        headers=owner_headers,
        json={"visibility": "link_only"},
    ).status_code == 200
    publish_event(client, owner_headers, event["id"])
    share_link = client.post(
        f"/api/events/{event['id']}/share-links",
        headers=owner_headers,
        json={},
    )
    assert share_link.status_code == 201
    payload = {
        "token": share_link.json()["token"],
        "status": "going",
        "guest_name": "Guest attendee",
    }

    first = client.post(
        "/api/share-links/respond",
        json=payload,
        headers={"Idempotency-Key": "guest-rsvp-request-1"},
    )
    retry = client.post(
        "/api/share-links/respond",
        json=payload,
        headers={"Idempotency-Key": "guest-rsvp-request-1"},
    )

    assert first.status_code == retry.status_code == 200
    assert first.json()["id"] != retry.json()["id"]
    assert client.get(
        "/api/notifications", headers=owner_headers
    ).json()["total"] == 1


def test_event_and_personal_reminder_permissions_validation_and_cancellation(
    client: TestClient,
):
    owner, owner_headers = create_user(client, "owner@example.com")
    collaborator, collaborator_headers = create_user(
        client, "collaborator@example.com"
    )
    attendee, attendee_headers = create_user(client, "attendee@example.com")
    _, outsider_headers = create_user(client, "outsider@example.com")
    event = create_event(client, owner_headers)
    event_id = event["id"]
    assert client.put(
        f"/api/events/{event_id}/collaborators/{collaborator['id']}",
        headers=owner_headers,
    ).status_code == 200
    publish_event(client, owner_headers, event_id)
    add_registered_invitee(client, event_id, owner_headers, attendee)

    reminder_path = f"/api/events/{event_id}/reminders"
    created = client.post(
        reminder_path,
        headers=collaborator_headers,
        json={"minutes_before": 60},
    )
    assert created.status_code == 201
    reminder_id = created.json()["id"]
    assert client.get(reminder_path, headers=collaborator_headers).status_code == 200
    assert client.post(
        reminder_path,
        headers=outsider_headers,
        json={"minutes_before": 60},
    ).status_code == 404
    assert client.post(
        reminder_path,
        headers=owner_headers,
        json={"minutes_before": 60},
    ).status_code == 409
    assert client.post(
        reminder_path,
        headers=owner_headers,
        json={"minutes_before": 2},
    ).status_code == 422

    personal_path = f"/api/events/{event_id}/my-reminders"
    remind_at = datetime.now(timezone.utc) + timedelta(hours=1)
    personal = client.post(
        personal_path,
        headers=attendee_headers,
        json={"remind_at": remind_at.isoformat()},
    )
    assert personal.status_code == 201
    personal_id = personal.json()["id"]
    assert client.get(
        "/api/me/reminders", headers=attendee_headers
    ).json()[0]["id"] == personal_id
    assert client.post(
        personal_path,
        headers=outsider_headers,
        json={"remind_at": remind_at.isoformat()},
    ).status_code == 404
    assert client.patch(
        f"/api/me/reminders/{personal_id}",
        headers=outsider_headers,
        json={"remind_at": (remind_at + timedelta(minutes=5)).isoformat()},
    ).status_code == 404
    assert client.patch(
        f"/api/me/reminders/{personal_id}",
        headers=attendee_headers,
        json={"remind_at": (remind_at + timedelta(minutes=5)).isoformat()},
    ).status_code == 200

    with client.app.state.test_session_factory() as db:
        assert db.get(EventReminder, UUID(reminder_id)).cancelled_at is None
        assert db.get(UserEventReminder, UUID(personal_id)).cancelled_at is None

    cancelled = client.post(
        f"/api/events/{event_id}/cancel", headers=owner_headers
    )
    assert cancelled.status_code == 200
    with client.app.state.test_session_factory() as db:
        assert db.get(EventReminder, UUID(reminder_id)).cancelled_at is not None
        assert db.get(UserEventReminder, UUID(personal_id)).cancelled_at is not None

    past_start = datetime.now(timezone.utc) - timedelta(hours=3)
    past_event = create_event(client, owner_headers, start=past_start)
    assert client.post(
        f"/api/events/{past_event['id']}/reminders",
        headers=owner_headers,
        json={"minutes_before": 5},
    ).status_code == 409


def test_event_wide_reminder_recipient_rsvp_eligibility(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    users = {}
    headers_by_name = {}
    for name in ("going", "maybe", "declined", "invitation-only"):
        user, headers = create_user(client, f"{name}@example.com")
        users[name] = user
        headers_by_name[name] = headers

    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(minutes=10))
    publish_event(client, owner_headers, event["id"])
    for user in users.values():
        add_registered_invitee(client, event["id"], owner_headers, user)
    respond_as(client, event["id"], headers_by_name["going"], "going")
    respond_as(client, event["id"], headers_by_name["maybe"], "maybe")
    respond_as(client, event["id"], headers_by_name["declined"], "declined")

    created = client.post(
        f"/api/events/{event['id']}/reminders",
        headers=owner_headers,
        json={"minutes_before": 5},
    )
    assert created.status_code == 201
    from app.services.reminder_processor import process_due_reminders

    with client.app.state.test_session_factory() as db:
        result = process_due_reminders(db, now=base + timedelta(minutes=6))
        assert result["delivered"] == 1
        reminder_notifications = list(
            db.scalars(
                select(Notification).where(
                    Notification.event_id == UUID(event["id"]),
                    Notification.notification_type == NotificationType.REMINDER,
                )
            ).all()
        )
        recipient_ids = {str(row.user_id) for row in reminder_notifications}
        assert recipient_ids == {
            users["going"]["id"],
            users["maybe"]["id"],
            users["invitation-only"]["id"],
        }
        assert users["declined"]["id"] not in recipient_ids


def test_personal_reminders_cancel_only_on_decline(client: TestClient):
    _, owner_headers = create_user(client, "owner@example.com")
    attendee, attendee_headers = create_user(client, "attendee@example.com")
    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(hours=3))
    publish_event(client, owner_headers, event["id"])
    add_registered_invitee(client, event["id"], owner_headers, attendee)
    remind_at = base + timedelta(hours=1)
    reminder_response = client.post(
        f"/api/events/{event['id']}/my-reminders",
        headers=attendee_headers,
        json={"remind_at": remind_at.isoformat()},
    )
    assert reminder_response.status_code == 201
    reminder_id = UUID(reminder_response.json()["id"])

    respond_as(client, event["id"], attendee_headers, "going")
    respond_as(client, event["id"], attendee_headers, "maybe")
    with client.app.state.test_session_factory() as db:
        assert db.get(UserEventReminder, reminder_id).cancelled_at is None

    respond_as(client, event["id"], attendee_headers, "declined")
    with client.app.state.test_session_factory() as db:
        reminder = db.get(UserEventReminder, reminder_id)
        assert reminder.cancelled_at is not None
        assert reminder.next_attempt_at is None


@pytest.mark.parametrize("rsvp_status", ["going", "maybe"])
def test_revoking_invitation_after_rsvp_cancels_personal_reminder(
    client: TestClient, rsvp_status: str
):
    _, owner_headers = create_user(client, "owner@example.com")
    attendee, attendee_headers = create_user(client, "attendee@example.com")
    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(hours=3))
    publish_event(client, owner_headers, event["id"])
    invitation = add_registered_invitee(
        client, event["id"], owner_headers, attendee
    )
    respond_as(client, event["id"], attendee_headers, rsvp_status)
    reminder_response = client.post(
        f"/api/events/{event['id']}/my-reminders",
        headers=attendee_headers,
        json={"remind_at": (base + timedelta(hours=1)).isoformat()},
    )
    assert reminder_response.status_code == 201
    reminder_id = UUID(reminder_response.json()["id"])

    revoked = client.delete(
        f"/api/events/{event['id']}/invitations/{invitation['id']}",
        headers=owner_headers,
    )
    assert revoked.status_code == 204
    with client.app.state.test_session_factory() as db:
        reminder = db.get(UserEventReminder, reminder_id)
        assert reminder.cancelled_at is not None
        assert reminder.next_attempt_at is None


def test_revoked_rsvp_is_excluded_but_active_alternative_restores_eligibility(
    client: TestClient,
):
    from app.services.reminder_processor import process_due_reminders
    from app.services.reminders import _is_eligible_attendee

    _, owner_headers = create_user(client, "owner@example.com")
    revoked_user, revoked_headers = create_user(client, "revoked@example.com")
    alternate_user, alternate_headers = create_user(
        client, "alternate@example.com"
    )
    declined_user, declined_headers = create_user(
        client, "declined@example.com"
    )
    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(minutes=10))
    publish_event(client, owner_headers, event["id"])

    revoked_invitation = add_registered_invitee(
        client, event["id"], owner_headers, revoked_user
    )
    alternate_invitation = add_registered_invitee(
        client, event["id"], owner_headers, alternate_user
    )
    add_registered_invitee(client, event["id"], owner_headers, declined_user)
    respond_as(client, event["id"], revoked_headers, "going")
    respond_as(client, event["id"], alternate_headers, "maybe")
    respond_as(client, event["id"], declined_headers, "declined")

    for user, headers, invitation in (
        (revoked_user, revoked_headers, revoked_invitation),
        (alternate_user, alternate_headers, alternate_invitation),
    ):
        personal = client.post(
            f"/api/events/{event['id']}/my-reminders",
            headers=headers,
            json={"remind_at": (base + timedelta(minutes=3)).isoformat()},
        )
        assert personal.status_code == 201
        if user["id"] == revoked_user["id"]:
            revoked_reminder_id = UUID(personal.json()["id"])
        else:
            alternate_reminder_id = UUID(personal.json()["id"])

    assert client.delete(
        f"/api/events/{event['id']}/invitations/{revoked_invitation['id']}",
        headers=owner_headers,
    ).status_code == 204
    assert client.delete(
        f"/api/events/{event['id']}/invitations/{alternate_invitation['id']}",
        headers=owner_headers,
    ).status_code == 204

    with client.app.state.test_session_factory() as db:
        # PostgreSQL's partial unique index allows a new active invitation after
        # revocation; SQLite's test index is not partial, so remove it for this case.
        db.execute(text("DROP INDEX uq_invitations_event_invitee_user"))
        db.commit()

    new_invitation = add_registered_invitee(
        client, event["id"], owner_headers, alternate_user
    )
    assert new_invitation["id"] != alternate_invitation["id"]
    new_alternate_reminder = client.post(
        f"/api/events/{event['id']}/my-reminders",
        headers=alternate_headers,
        json={"remind_at": (base + timedelta(minutes=4)).isoformat()},
    )
    assert new_alternate_reminder.status_code == 201

    event_reminder = client.post(
        f"/api/events/{event['id']}/reminders",
        headers=owner_headers,
        json={"minutes_before": 5},
    )
    assert event_reminder.status_code == 201
    with client.app.state.test_session_factory() as db:
        assert not _is_eligible_attendee(
            db, UUID(event["id"]), UUID(revoked_user["id"]), base
        )
        assert _is_eligible_attendee(
            db, UUID(event["id"]), UUID(alternate_user["id"]), base
        )
        assert not _is_eligible_attendee(
            db, UUID(event["id"]), UUID(declined_user["id"]), base
        )
        result = process_due_reminders(db, now=base + timedelta(minutes=6))
        assert result["delivered"] == 2
        revoked_reminder = db.get(UserEventReminder, revoked_reminder_id)
        alternate_reminder = db.get(UserEventReminder, alternate_reminder_id)
        assert revoked_reminder.cancelled_at is not None
        assert alternate_reminder.cancelled_at is not None

        reminder_notifications = list(
            db.scalars(
                select(Notification).where(
                    Notification.event_id == UUID(event["id"]),
                    Notification.notification_type == NotificationType.REMINDER,
                )
            ).all()
        )
        event_wide_recipients = {
            str(notification.user_id)
            for notification in reminder_notifications
            if notification.idempotency_key.startswith("event-reminder:")
        }
        assert event_wide_recipients == {alternate_user["id"]}
        assert revoked_user["id"] not in event_wide_recipients
        assert declined_user["id"] not in event_wide_recipients
        assert any(
            notification.user_id == UUID(alternate_user["id"])
            and notification.idempotency_key.startswith("user-event-reminder:")
            for notification in reminder_notifications
        )


def test_processor_cancels_stale_personal_reminder_for_declined_attendee(
    client: TestClient,
):
    from app.services.reminder_processor import process_due_reminders

    _, owner_headers = create_user(client, "owner@example.com")
    attendee, attendee_headers = create_user(client, "attendee@example.com")
    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(minutes=10))
    publish_event(client, owner_headers, event["id"])
    add_registered_invitee(client, event["id"], owner_headers, attendee)
    respond_as(client, event["id"], attendee_headers, "going")
    reminder_response = client.post(
        f"/api/events/{event['id']}/my-reminders",
        headers=attendee_headers,
        json={"remind_at": (base + timedelta(minutes=5)).isoformat()},
    )
    assert reminder_response.status_code == 201
    reminder_id = UUID(reminder_response.json()["id"])

    with client.app.state.test_session_factory() as db:
        rsvp = db.scalar(
            select(RSVP).where(
                RSVP.event_id == UUID(event["id"]),
                RSVP.user_id == UUID(attendee["id"]),
            )
        )
        rsvp.status = RSVPStatus.CANT_MAKE_IT
        db.commit()
        result = process_due_reminders(db, now=base + timedelta(minutes=6))
        reminder = db.get(UserEventReminder, reminder_id)
        assert result["cancelled"] == 1
        assert result["failed"] == 0
        assert reminder.cancelled_at is not None
        assert db.scalar(
            select(Notification.id).where(
                Notification.notification_type == NotificationType.REMINDER,
                Notification.user_id == UUID(attendee["id"]),
            )
        ) is None


def test_invitation_revocation_and_expiry_cancel_personal_reminders(
    client: TestClient,
):
    from app.services.reminder_processor import process_due_reminders

    _, owner_headers = create_user(client, "owner@example.com")
    revoked_user, revoked_headers = create_user(
        client, "revoked-attendee@example.com"
    )
    expired_user, expired_headers = create_user(
        client, "expired-attendee@example.com"
    )
    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(minutes=10))
    publish_event(client, owner_headers, event["id"])
    revoked_invitation = add_registered_invitee(
        client, event["id"], owner_headers, revoked_user
    )
    expired_invitation = add_registered_invitee(
        client, event["id"], owner_headers, expired_user
    )
    remind_at = base + timedelta(minutes=5)

    reminder_ids = {}
    for key, headers in (
        ("revoked", revoked_headers),
        ("expired", expired_headers),
    ):
        response = client.post(
            f"/api/events/{event['id']}/my-reminders",
            headers=headers,
            json={"remind_at": remind_at.isoformat()},
        )
        assert response.status_code == 201
        reminder_ids[key] = UUID(response.json()["id"])

    revoke_response = client.delete(
        f"/api/events/{event['id']}/invitations/{revoked_invitation['id']}",
        headers=owner_headers,
    )
    assert revoke_response.status_code == 204
    with client.app.state.test_session_factory() as db:
        revoked_reminder = db.get(UserEventReminder, reminder_ids["revoked"])
        assert revoked_reminder.cancelled_at is not None

        invitation = db.get(Invitation, UUID(expired_invitation["id"]))
        invitation.expires_at = base + timedelta(minutes=4)
        db.commit()
        result = process_due_reminders(db, now=base + timedelta(minutes=6))
        expired_reminder = db.get(UserEventReminder, reminder_ids["expired"])
        assert result["cancelled"] == 1
        assert result["failed"] == 0
        assert expired_reminder.cancelled_at is not None


def test_concurrent_duplicate_notification_insert_uses_recoverable_savepoint(
    client: TestClient, monkeypatch
):
    user, _ = create_user(client, "notification-recipient@example.com")
    with client.app.state.test_session_factory() as db:
        first = create_notification(
            db,
            user_id=UUID(user["id"]),
            event_id=None,
            notification_type=NotificationType.REMINDER,
            title="Reminder",
            body="An event is coming up.",
            idempotency_key="concurrent-notification-key",
        )
        db.commit()

        scalar = db.scalar
        first_lookup = True

        def simulate_concurrent_first_lookup(statement):
            nonlocal first_lookup
            if first_lookup:
                first_lookup = False
                return None
            return scalar(statement)

        monkeypatch.setattr(db, "scalar", simulate_concurrent_first_lookup)
        duplicate = create_notification(
            db,
            user_id=UUID(user["id"]),
            event_id=None,
            notification_type=NotificationType.REMINDER,
            title="Reminder",
            body="An event is coming up.",
            idempotency_key="concurrent-notification-key",
        )

        assert duplicate.id == first.id
        assert db.scalar(
            select(Notification.id).where(
                Notification.idempotency_key == "concurrent-notification-key"
            )
        ) == first.id
        db.rollback()


def test_reminder_processor_delivers_once_with_timezone_normalization(client: TestClient):
    from app.services.reminder_processor import process_due_reminders

    owner, owner_headers = create_user(client, "owner@example.com")
    attendee, attendee_headers = create_user(client, "attendee@example.com")
    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(minutes=10))
    publish_event(client, owner_headers, event["id"])
    add_registered_invitee(client, event["id"], owner_headers, attendee)

    event_reminder = client.post(
        f"/api/events/{event['id']}/reminders",
        headers=owner_headers,
        json={"minutes_before": 5},
    )
    assert event_reminder.status_code == 201
    assert event_reminder.json()["remind_at"].endswith("Z")
    personal_reminder = client.post(
        f"/api/events/{event['id']}/my-reminders",
        headers=attendee_headers,
        json={
            "remind_at": (base + timedelta(minutes=5))
            .astimezone(ZoneInfo("Africa/Nairobi"))
            .isoformat()
        },
    )
    assert personal_reminder.status_code == 201
    assert personal_reminder.json()["remind_at"].endswith("Z")

    with client.app.state.test_session_factory() as db:
        first_batch = process_due_reminders(
            db, now=base + timedelta(minutes=6), limit=1
        )
        assert first_batch["processed"] == first_batch["delivered"] == 1
        second_batch = process_due_reminders(
            db, now=base + timedelta(minutes=7), limit=1
        )
        assert second_batch["processed"] == second_batch["delivered"] == 1
        repeated = process_due_reminders(db, now=base + timedelta(minutes=8))
        assert repeated["processed"] == 0
        notifications = list(
            db.scalars(
                select(Notification).where(
                    Notification.notification_type == NotificationType.REMINDER
                )
            ).all()
        )
        assert len(notifications) == 2
        assert all(notification.sent_at is not None for notification in notifications)


def test_reminder_processor_records_failures_and_retries(client: TestClient, monkeypatch):
    import app.services.reminder_processor as processor

    owner, owner_headers = create_user(client, "owner@example.com")
    base = datetime.now(timezone.utc)
    event = create_event(client, owner_headers, start=base + timedelta(minutes=10))
    publish_event(client, owner_headers, event["id"])
    attendee, _ = create_user(client, "attendee@example.com")
    add_registered_invitee(client, event["id"], owner_headers, attendee)
    created = client.post(
        f"/api/events/{event['id']}/reminders",
        headers=owner_headers,
        json={"minutes_before": 5},
    )
    assert created.status_code == 201
    reminder_id = UUID(created.json()["id"])
    original_create_notification = processor.create_notification

    def fail_delivery(*args, **kwargs):
        raise RuntimeError("temporary storage failure")

    monkeypatch.setattr(processor, "create_notification", fail_delivery)
    with client.app.state.test_session_factory() as db:
        failed = processor.process_due_reminders(
            db, now=base + timedelta(minutes=6)
        )
        reminder = db.get(EventReminder, reminder_id)
        assert failed["failed"] == 1
        assert reminder.attempts == 1
        assert reminder.last_error == "temporary storage failure"
        retry_at = reminder.next_attempt_at.replace(tzinfo=timezone.utc)
        not_yet_due = processor.process_due_reminders(db, now=retry_at - timedelta(seconds=1))
        assert not_yet_due["processed"] == 0

        monkeypatch.setattr(processor, "create_notification", original_create_notification)
        retried = processor.process_due_reminders(db, now=retry_at + timedelta(seconds=1))
        assert retried["delivered"] == 1
        reminder = db.get(EventReminder, reminder_id)
        assert reminder.sent_at is not None
        assert reminder.attempts == 2
        assert reminder.last_error is None


def test_due_reminder_query_uses_postgresql_skip_locked():
    from app.models.event import Event
    from app.services.reminder_processor import (
        _due_reminder_candidates,
        _locked_due_reminders_statement,
        _stale_reminder_candidates,
    )

    now = datetime.now(timezone.utc)
    candidates = _due_reminder_candidates(
        now,
        limit=10,
        max_attempts=5,
    )
    candidate_sql = str(
        candidates.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "LIMIT 10" in candidate_sql
    stale_sql = str(
        _stale_reminder_candidates(now, 10).compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "LIMIT 10" in stale_sql

    statement = _locked_due_reminders_statement(
        EventReminder,
        [UUID(int=1)],
        now,
        5,
    )
    sql = str(statement.compile(dialect=postgresql.dialect()))

    assert "FOR UPDATE OF event_reminders, events SKIP LOCKED" in sql
