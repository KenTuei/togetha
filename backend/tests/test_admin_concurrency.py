from collections.abc import Callable
from threading import Barrier, Thread
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.enums import UserRole
from app.models.user import User
from app.services.admin import (
    AdminActionConflictError,
    set_admin_user_role,
    set_admin_user_status,
)


TEST_DATABASE_NAME = "togetha_admin_concurrency_test"
BARRIER_TIMEOUT_SECONDS = 10
LOCK_TIMEOUT_SECONDS = 5
THREAD_JOIN_TIMEOUT_SECONDS = 30


@pytest.fixture(scope="module")
def postgres_engine() -> Engine:
    url = settings.database_url
    assert url.get_backend_name() == "postgresql", (
        "Admin concurrency tests require PostgreSQL."
    )
    assert url.database == TEST_DATABASE_NAME, (
        f"Refusing to run against database {url.database!r}; "
        f"expected {TEST_DATABASE_NAME!r}."
    )

    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            connected_database = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()
        assert connected_database == TEST_DATABASE_NAME, (
            f"Connected to {connected_database!r}; "
            f"expected {TEST_DATABASE_NAME!r}."
        )
        yield engine
    finally:
        engine.dispose()


def _create_admin_pair(engine: Engine) -> tuple[User, User]:
    suffix = uuid4().hex
    with Session(engine, expire_on_commit=False) as db:
        admins = [
            User(
                email=f"concurrency-admin-{suffix}-{index}@example.com",
                password_hash="unused",
                display_name=f"Concurrency Admin {index}",
                is_active=True,
                role=UserRole.ADMIN,
            )
            for index in (1, 2)
        ]
        db.add_all(admins)
        db.commit()
        return admins[0], admins[1]


def _cleanup_admin_pair(engine: Engine, admin_ids: tuple[UUID, UUID]) -> None:
    with Session(engine) as db:
        db.execute(delete(User).where(User.id.in_(admin_ids)))
        db.commit()


def _run_competing_operations(
    engine: Engine,
    admin_ids: tuple[UUID, UUID],
    operation: Callable[[Session, UUID, UUID], None],
) -> tuple[
    list[str],
    list[tuple[str, BaseException]],
    list[int],
    list[Thread],
]:
    barrier = Barrier(2, timeout=BARRIER_TIMEOUT_SECONDS)
    successes: list[str] = []
    failures: list[tuple[str, BaseException]] = []
    backend_pids: list[int] = []

    def worker(worker_name: str, target_id: UUID, current_admin_id: UUID) -> None:
        with Session(engine) as db:
            try:
                db.execute(
                    text(
                        f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT_SECONDS}s'"
                    )
                )
                backend_pid = db.execute(
                    text("SELECT pg_backend_pid()")
                ).scalar_one()
                backend_pids.append(int(backend_pid))
                barrier.wait(timeout=BARRIER_TIMEOUT_SECONDS)
                operation(db, target_id, current_admin_id)
                successes.append(worker_name)
            except BaseException as error:
                db.rollback()
                failures.append((worker_name, error))

    threads = [
        Thread(
            target=worker,
            args=(f"worker-{index}", target_id, current_admin_id),
            name=f"admin-concurrency-{index}",
        )
        for index, (target_id, current_admin_id) in enumerate(
            (
                (admin_ids[1], admin_ids[0]),
                (admin_ids[0], admin_ids[1]),
            )
        )
    ]

    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=THREAD_JOIN_TIMEOUT_SECONDS)

    return successes, failures, backend_pids, threads


def _assert_one_admin_remains(
    engine: Engine,
    admin_ids: tuple[UUID, UUID],
    successes: list[str],
    failures: list[tuple[str, BaseException]],
) -> None:
    assert len(successes) == 1, f"Unexpected successes: {successes}"
    assert len(failures) == 1, (
        f"Unexpected worker failures: "
        f"{[(name, type(error).__name__, str(error)) for name, error in failures]}"
    )
    worker_name, error = failures[0]
    assert isinstance(error, AdminActionConflictError), (
        f"{worker_name} raised {type(error).__name__}: {error}"
    )

    with Session(engine) as db:
        remaining_admins = db.scalars(
            select(User)
            .where(
                User.id.in_(admin_ids),
                User.role == UserRole.ADMIN,
                User.is_active.is_(True),
            )
        ).all()
    assert remaining_admins, "No active test administrator remained."


def test_concurrent_deactivation_cannot_leave_zero_active_administrators(
    postgres_engine: Engine,
) -> None:
    admin_pair = _create_admin_pair(postgres_engine)
    admin_ids = (admin_pair[0].id, admin_pair[1].id)
    worker_threads: list[Thread] = []
    try:
        successes, failures, backend_pids, worker_threads = _run_competing_operations(
            postgres_engine,
            admin_ids,
            lambda db, target_id, current_admin_id: set_admin_user_status(
                db,
                user_id=target_id,
                is_active=False,
                current_admin_id=current_admin_id,
            ),
        )
        stuck_threads = [
            thread.name for thread in worker_threads if thread.is_alive()
        ]
        assert not stuck_threads, (
            f"Concurrency worker threads did not finish: {stuck_threads}"
        )
        assert len(set(backend_pids)) == 2, (
            f"Workers did not use distinct PostgreSQL backend PIDs: "
            f"{backend_pids}"
        )
        _assert_one_admin_remains(
            postgres_engine, admin_ids, successes, failures
        )
    finally:
        if not any(thread.is_alive() for thread in worker_threads):
            _cleanup_admin_pair(postgres_engine, admin_ids)


def test_concurrent_demotion_cannot_leave_zero_active_administrators(
    postgres_engine: Engine,
) -> None:
    admin_pair = _create_admin_pair(postgres_engine)
    admin_ids = (admin_pair[0].id, admin_pair[1].id)
    worker_threads: list[Thread] = []
    try:
        successes, failures, backend_pids, worker_threads = _run_competing_operations(
            postgres_engine,
            admin_ids,
            lambda db, target_id, current_admin_id: set_admin_user_role(
                db,
                user_id=target_id,
                role=UserRole.USER,
                current_admin_id=current_admin_id,
            ),
        )
        stuck_threads = [
            thread.name for thread in worker_threads if thread.is_alive()
        ]
        assert not stuck_threads, (
            f"Concurrency worker threads did not finish: {stuck_threads}"
        )
        assert len(set(backend_pids)) == 2, (
            f"Workers did not use distinct PostgreSQL backend PIDs: "
            f"{backend_pids}"
        )
        _assert_one_admin_remains(
            postgres_engine, admin_ids, successes, failures
        )
    finally:
        if not any(thread.is_alive() for thread in worker_threads):
            _cleanup_admin_pair(postgres_engine, admin_ids)
