from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.auth_session import AuthSession
from app.models.enums import EventStatus, UserRole
from app.models.event import Event
from app.models.rsvp import RSVP
from app.models.user import User
from app.schemas.admin import (
    AdminOverview,
    AdminUserDetail,
    AdminUserList,
    AdminUserRead,
)
from app.services.auth import revoke_user_refresh_sessions


class AdminUserNotFoundError(Exception):
    pass


class AdminActionConflictError(Exception):
    pass


def get_admin_overview(db: Session) -> AdminOverview:
    total_users = select(func.count(User.id)).scalar_subquery()
    active_users = (
        select(func.count(User.id))
        .where(User.is_active.is_(True))
        .scalar_subquery()
    )
    total_events = select(func.count(Event.id)).scalar_subquery()
    published_events = (
        select(func.count(Event.id))
        .where(Event.status == EventStatus.PUBLISHED)
        .scalar_subquery()
    )
    cancelled_events = (
        select(func.count(Event.id))
        .where(Event.status == EventStatus.CANCELLED)
        .scalar_subquery()
    )
    total_rsvps = select(func.count(RSVP.id)).scalar_subquery()
    row = db.execute(
        select(
            total_users,
            active_users,
            total_events,
            published_events,
            cancelled_events,
            total_rsvps,
        )
    ).one()
    total_user_count = int(row[0])
    active_user_count = int(row[1])
    return AdminOverview(
        total_users=total_user_count,
        active_users=active_user_count,
        inactive_users=total_user_count - active_user_count,
        total_events=int(row[2]),
        published_events=int(row[3]),
        cancelled_events=int(row[4]),
        total_rsvps=int(row[5]),
    )


def list_admin_users(
    db: Session,
    *,
    search: str | None,
    role: UserRole | None,
    is_active: bool | None,
    page: int,
    page_size: int,
) -> AdminUserList:
    filters = []
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            (User.email.ilike(term)) | (User.display_name.ilike(term))
        )
    if role is not None:
        filters.append(User.role == role)
    if is_active is not None:
        filters.append(User.is_active.is_(is_active))

    count_query = select(func.count(User.id))
    items_query = select(User)
    for filter_expression in filters:
        count_query = count_query.where(filter_expression)
        items_query = items_query.where(filter_expression)

    total = int(db.scalar(count_query) or 0)
    users = list(
        db.scalars(
            items_query.order_by(User.created_at.desc(), User.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return AdminUserList(
        items=[AdminUserRead.model_validate(user) for user in users],
        total=total,
        page=page,
        page_size=page_size,
    )


def get_admin_user(db: Session, user_id: UUID) -> AdminUserDetail:
    event_count = (
        select(func.count(Event.id))
        .where(Event.owner_id == user_id)
        .scalar_subquery()
    )
    rsvp_count = (
        select(func.count(RSVP.id))
        .where(RSVP.user_id == user_id)
        .scalar_subquery()
    )
    active_session_count = (
        select(func.count(AuthSession.id))
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(timezone.utc),
        )
        .scalar_subquery()
    )
    row = db.execute(
        select(User, event_count, rsvp_count, active_session_count).where(
            User.id == user_id
        )
    ).one_or_none()
    if row is None:
        raise AdminUserNotFoundError

    user, owned_events, rsvps, sessions = row
    return AdminUserDetail(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        role=user.role,
        created_at=user.created_at,
        updated_at=user.updated_at,
        event_count=int(owned_events),
        rsvp_count=int(rsvps),
        active_session_count=int(sessions),
    )


def _lock_active_administrators(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
            .order_by(User.id)
            .with_for_update()
        ).all()
    )


def set_admin_user_status(
    db: Session,
    *,
    user_id: UUID,
    is_active: bool,
    current_admin_id: UUID,
) -> User:
    if not is_active:
        target = db.get(User, user_id)
        if target is None:
            raise AdminUserNotFoundError
        if target.id == current_admin_id:
            raise AdminActionConflictError(
                "Administrators cannot deactivate themselves."
            )
        if target.role == UserRole.ADMIN and target.is_active:
            active_admins = _lock_active_administrators(db)
            if len(active_admins) <= 1:
                raise AdminActionConflictError(
                    "The last active administrator cannot be deactivated."
                )

    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise AdminUserNotFoundError
    if user.is_active == is_active:
        return user

    user.is_active = is_active
    if not is_active:
        revoke_user_refresh_sessions(db, user.id)
    db.commit()
    db.refresh(user)
    return user


def set_admin_user_role(
    db: Session,
    *,
    user_id: UUID,
    role: UserRole,
    current_admin_id: UUID,
) -> User:
    if role == UserRole.USER:
        target = db.get(User, user_id)
        if target is None:
            raise AdminUserNotFoundError
        if target.id == current_admin_id:
            raise AdminActionConflictError(
                "Administrators cannot demote themselves."
            )
        if target.role == UserRole.ADMIN and target.is_active:
            active_admins = _lock_active_administrators(db)
            if len(active_admins) <= 1:
                raise AdminActionConflictError(
                    "The last active administrator cannot be demoted."
                )

    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise AdminUserNotFoundError
    if role == user.role:
        return user

    user.role = role
    revoke_user_refresh_sessions(db, user.id)
    db.commit()
    db.refresh(user)
    return user
