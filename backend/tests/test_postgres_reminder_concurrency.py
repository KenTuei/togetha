import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event as ThreadEvent
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def test_postgres_workers_skip_locked_event_reminder(monkeypatch):
    database_url_text = os.getenv("TOGETHA_TEST_DATABASE_URL")
    if not database_url_text:
        pytest.skip("TOGETHA_TEST_DATABASE_URL is not set")

    database_url = make_url(database_url_text)
    if database_url.get_backend_name() != "postgresql":
        pytest.fail("TOGETHA_TEST_DATABASE_URL must point to PostgreSQL")
    if database_url.database != "togetha_concurrency_test":
        pytest.fail(
            "TOGETHA_TEST_DATABASE_URL must use the "
            "'togetha_concurrency_test' database"
        )
    if database_url.drivername == "postgresql":
        database_url = database_url.set(drivername="postgresql+psycopg")

    from app.db.session import SessionLocal
    from app.models.enums import EventStatus, EventVisibility, NotificationType
    from app.models.event import Event, EventReminder
    from app.models.invitation import Invitation
    from app.models.notification import Notification
    from app.models.user import User
    import app.services.reminder_processor as processor

    test_engine = create_engine(
        database_url,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )
    session_factory = sessionmaker(
        bind=test_engine,
        autoflush=SessionLocal.kw["autoflush"],
        autocommit=SessionLocal.kw["autocommit"],
    )

    user_id = uuid4()
    event_id = uuid4()
    reminder_id = uuid4()
    invitation_id = uuid4()
    now = datetime.now(timezone.utc)
    idempotency_key = f"event-reminder:{reminder_id}:{user_id}"
    delivery_paused = ThreadEvent()
    release_delivery = ThreadEvent()
    database_verified = False
    worker_b_future = None

    def set_transaction_timeouts(db):
        db.execute(text("SET LOCAL lock_timeout = '2s'"))
        db.execute(text("SET LOCAL statement_timeout = '5s'"))

    original_deliver_event_reminder = processor._deliver_event_reminder

    def pause_before_delivery(db, reminder, event, processed_at, max_attempts):
        delivery_paused.set()
        if not release_delivery.wait(timeout=10):
            raise TimeoutError("Worker A was not released to deliver the reminder")
        return original_deliver_event_reminder(
            db, reminder, event, processed_at, max_attempts
        )

    monkeypatch.setattr(
        processor, "_deliver_event_reminder", pause_before_delivery
    )

    def worker_a():
        with session_factory() as db:
            set_transaction_timeouts(db)
            return processor.process_due_reminders(
                db, now=now + timedelta(seconds=1)
            )

    def worker_b():
        with session_factory() as db:
            set_transaction_timeouts(db)
            return processor.process_due_reminders(
                db, now=now + timedelta(seconds=1)
            )

    try:
        with test_engine.connect() as connection:
            actual_database_name = connection.scalar(text("SELECT current_database()"))
        if actual_database_name != "togetha_concurrency_test":
            pytest.fail(
                "TOGETHA_TEST_DATABASE_URL connected to a database other than "
                "'togetha_concurrency_test'"
            )
        database_verified = True

        with session_factory() as db:
            user = User(
                id=user_id,
                email=f"{user_id}@concurrency-test.invalid",
                password_hash="test-only-not-a-real-password-hash",
                display_name="Concurrency Test",
                is_active=True,
            )
            event = Event(
                id=event_id,
                owner_id=user_id,
                title=f"Reminder concurrency {event_id}",
                status=EventStatus.PUBLISHED,
                visibility=EventVisibility.PRIVATE,
                starts_at=now + timedelta(hours=1),
                ends_at=now + timedelta(hours=2),
                timezone="UTC",
                published_at=now,
            )
            invitation = Invitation(
                id=invitation_id,
                event_id=event_id,
                inviter_id=user_id,
                invitee_user_id=user_id,
                token_hash=hashlib.sha256(uuid4().bytes).hexdigest(),
            )
            reminder = EventReminder(
                id=reminder_id,
                event_id=event_id,
                created_by_user_id=user_id,
                remind_at=now - timedelta(minutes=1),
            )
            db.add_all((user, event, invitation, reminder))
            db.commit()

        with ThreadPoolExecutor(max_workers=2) as workers:
            worker_a_future = workers.submit(worker_a)
            try:
                if not delivery_paused.wait(timeout=10):
                    worker_a_future.result(timeout=1)
                    pytest.fail(
                        "Worker A did not reach reminder delivery in time"
                    )

                worker_b_future = workers.submit(worker_b)
                worker_b_result = worker_b_future.result(timeout=8)
                assert worker_b_result["processed"] == 0
                assert worker_b_result["delivered"] == 0
            finally:
                release_delivery.set()
                worker_a_result = worker_a_future.result(timeout=12)

        assert worker_a_result["processed"] == 1
        assert worker_a_result["delivered"] == 1
        assert worker_a_result["failed"] == 0
        assert worker_a_result["cancelled"] == 0

        with session_factory() as db:
            reminder = db.get(EventReminder, reminder_id)
            assert reminder is not None
            assert reminder.sent_at is not None

            notifications = list(
                db.scalars(
                    select(Notification).where(
                        Notification.idempotency_key == idempotency_key,
                        Notification.event_id == event_id,
                        Notification.user_id == user_id,
                        Notification.notification_type == NotificationType.REMINDER,
                    )
                ).all()
            )
            assert len(notifications) == 1
            assert notifications[0].sent_at is not None
    finally:
        release_delivery.set()
        try:
            if database_verified:
                with session_factory() as db:
                    db.execute(
                        delete(Notification).where(
                            Notification.idempotency_key == idempotency_key
                        )
                    )
                    db.execute(
                        delete(EventReminder).where(EventReminder.id == reminder_id)
                    )
                    db.execute(
                        delete(Invitation).where(Invitation.id == invitation_id)
                    )
                    db.execute(delete(Event).where(Event.id == event_id))
                    db.execute(delete(User).where(User.id == user_id))
                    db.commit()
        finally:
            test_engine.dispose()
