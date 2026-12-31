from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    refresh_token_expiry,
    verify_password,
)
from app.models.auth_session import AuthSession
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import (
    TokenResponse,
    UserCreate,
    UserLogin,
    normalize_email_address,
)


class DuplicateEmailError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class InvalidRefreshTokenError(Exception):
    pass


class UserNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class IssuedTokens:
    response: TokenResponse
    refresh_token_hash: str


def register_user(db: Session, request: UserCreate) -> User:
    email = normalize_email_address(str(request.email))
    existing_user = db.scalar(
        select(User).where(func.lower(User.email) == email)
    )
    if existing_user is not None:
        raise DuplicateEmailError

    user = User(
        email=email,
        password_hash=hash_password(request.password),
        display_name=request.display_name,
        is_active=True,
        role=UserRole.USER,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        diagnostic = getattr(error.orig, "diag", None)
        constraint_name = getattr(diagnostic, "constraint_name", None)
        if (
            constraint_name == "uq_users_email_lower"
            or "uq_users_email_lower" in str(error.orig)
        ):
            raise DuplicateEmailError from error
        raise
    db.refresh(user)
    return user


def _issued_tokens(user_id: UUID) -> IssuedTokens:
    refresh_token = generate_refresh_token()
    return IssuedTokens(
        response=TokenResponse(
            access_token=create_access_token(user_id),
            refresh_token=refresh_token,
            expires_in=settings.jwt_access_token_minutes * 60,
        ),
        refresh_token_hash=hash_refresh_token(refresh_token),
    )


def authenticate_user(db: Session, request: UserLogin) -> IssuedTokens:
    email = normalize_email_address(str(request.email))
    identity = db.execute(
        select(User.id, User.password_hash, User.is_active).where(
            func.lower(User.email) == email
        )
    ).one_or_none()
    password_is_valid = verify_password(
        identity.password_hash if identity is not None else None,
        request.password,
    )
    if not password_is_valid or identity is None or not identity.is_active:
        raise InvalidCredentialsError

    locked_identity = db.execute(
        select(User.id, User.is_active)
        .where(User.id == identity.id)
        .with_for_update()
    ).one_or_none()
    if locked_identity is None or not locked_identity.is_active:
        raise InvalidCredentialsError

    issued = _issued_tokens(identity.id)
    db.add(
        AuthSession(
            user_id=identity.id,
            token_hash=issued.refresh_token_hash,
            expires_at=refresh_token_expiry(),
        )
    )
    db.commit()
    return issued


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def refresh_tokens(db: Session, raw_refresh_token: str) -> IssuedTokens:
    token_hash = hash_refresh_token(raw_refresh_token)
    token_owner = db.execute(
        select(AuthSession.id, AuthSession.user_id).where(
            AuthSession.token_hash == token_hash
        )
    ).one_or_none()
    if token_owner is None:
        raise InvalidRefreshTokenError

    user = db.scalar(
        select(User).where(User.id == token_owner.user_id).with_for_update()
    )
    if user is None:
        raise InvalidRefreshTokenError

    session = db.scalar(
        select(AuthSession)
        .where(AuthSession.id == token_owner.id)
        .with_for_update()
    )
    if session is None:
        raise InvalidRefreshTokenError

    now = datetime.now(timezone.utc)
    if session.revoked_at is not None:
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.id != session.id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        db.commit()
        raise InvalidRefreshTokenError

    if _utc_datetime(session.expires_at) <= now:
        raise InvalidRefreshTokenError

    if not user.is_active:
        session.revoked_at = now
        db.commit()
        raise InvalidRefreshTokenError

    issued = _issued_tokens(user.id)
    session.revoked_at = now
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=issued.refresh_token_hash,
            expires_at=refresh_token_expiry(),
        )
    )
    db.commit()
    return issued


def revoke_refresh_token(db: Session, raw_refresh_token: str) -> None:
    session = db.scalar(
        select(AuthSession)
        .where(AuthSession.token_hash == hash_refresh_token(raw_refresh_token))
        .with_for_update()
    )
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()


def revoke_user_refresh_sessions(db: Session, user_id: UUID) -> int:
    now = datetime.now(timezone.utc)
    result = db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    return result.rowcount or 0


def set_user_role(db: Session, user_id: UUID, role: UserRole) -> User:
    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
    )
    if user is None:
        raise UserNotFoundError
    if user.role == role:
        return user

    user.role = role
    revoke_user_refresh_sessions(db, user_id)
    db.commit()
    db.refresh(user)
    return user


def set_user_active(db: Session, user_id: UUID, is_active: bool) -> User:
    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
    )
    if user is None:
        raise UserNotFoundError
    if user.is_active == is_active:
        return user

    user.is_active = is_active
    revoke_user_refresh_sessions(db, user_id)
    db.commit()
    db.refresh(user)
    return user
