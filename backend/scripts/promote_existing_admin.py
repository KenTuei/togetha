import argparse
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.auth import normalize_email_address
from app.services.auth import UserNotFoundError, set_user_role


@dataclass(frozen=True)
class PromotionResult:
    user_id: UUID
    email: str
    previous_role: UserRole
    role: UserRole
    revoked_sessions: int
    already_admin: bool


class InactiveAccountError(Exception):
    pass


def prompt_for_confirmation(normalized_email: str, input_fn=input) -> str:
    return input_fn(
        f"Type exactly 'PROMOTE {normalized_email}' to confirm: "
    )


def promote_existing_admin(
    db: Session,
    email: str,
    confirmation: str,
) -> PromotionResult:
    normalized_email = normalize_email_address(email)
    expected_confirmation = f"PROMOTE {normalized_email}"
    if confirmation != expected_confirmation:
        raise ValueError(
            f"Confirmation must exactly match: {expected_confirmation}"
        )

    user = db.scalar(
        select(User)
        .where(func.lower(User.email) == normalized_email)
        .with_for_update()
    )
    if user is None:
        raise UserNotFoundError
    if not user.is_active:
        raise InactiveAccountError

    previous_role = user.role
    if previous_role == UserRole.ADMIN:
        return PromotionResult(
            user_id=user.id,
            email=user.email,
            previous_role=previous_role,
            role=UserRole.ADMIN,
            revoked_sessions=0,
            already_admin=True,
        )

    from app.models.auth_session import AuthSession

    active_sessions_before = len(
        list(
            db.scalars(
                select(AuthSession.id).where(
                    AuthSession.user_id == user.id,
                    AuthSession.revoked_at.is_(None),
                )
            ).all()
        )
    )
    updated = set_user_role(db, user.id, UserRole.ADMIN)
    return PromotionResult(
        user_id=updated.id,
        email=updated.email,
        previous_role=previous_role,
        role=updated.role,
        revoked_sessions=active_sessions_before,
        already_admin=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Promote an existing Togetha account to ADMIN."
    )
    parser.add_argument("--email", required=True)
    args = parser.parse_args()

    normalized_email = normalize_email_address(args.email)
    confirmation = prompt_for_confirmation(normalized_email)

    try:
        with SessionLocal() as db:
            result = promote_existing_admin(
                db,
                normalized_email,
                confirmation,
            )
    except ValueError as error:
        print(f"Refused: {error}")
        return 2
    except UserNotFoundError:
        print("Refused: no existing account matches the supplied email.")
        return 1
    except InactiveAccountError:
        print("Refused: inactive accounts cannot be promoted.")
        return 1

    if result.already_admin:
        print(
            f"{result.email} is already ADMIN; no sessions were revoked."
        )
    else:
        print(
            f"Promoted {result.email} ({result.user_id}) "
            f"from {result.previous_role.value} to {result.role.value}; "
            f"revoked {result.revoked_sessions} refresh session(s)."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
