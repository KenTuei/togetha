from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_admin
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.admin import (
    AdminOverview,
    AdminUserDetail,
    AdminUserList,
    AdminUserRoleUpdate,
    AdminUserStatusUpdate,
)
from app.services.admin import (
    AdminActionConflictError,
    AdminUserNotFoundError,
    get_admin_overview,
    get_admin_user,
    list_admin_users,
    set_admin_user_role,
    set_admin_user_status,
)

router = APIRouter(prefix="/admin", tags=["admin"])


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="User not found.",
    )


def _conflict(error: AdminActionConflictError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=str(error),
    )


@router.get("/overview", response_model=AdminOverview)
def overview(
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> AdminOverview:
    return get_admin_overview(db)


@router.get("/users", response_model=AdminUserList)
def list_users(
    search: str | None = Query(default=None, max_length=320),
    role: UserRole | None = None,
    is_active: bool | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> AdminUserList:
    return list_admin_users(
        db,
        search=search,
        role=role,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )


@router.get("/users/{user_id}", response_model=AdminUserDetail)
def read_user(
    user_id: UUID,
    db: Session = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> AdminUserDetail:
    try:
        return get_admin_user(db, user_id)
    except AdminUserNotFoundError:
        raise _not_found() from None


@router.patch("/users/{user_id}/status", response_model=AdminUserDetail)
def update_status(
    user_id: UUID,
    request: AdminUserStatusUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
) -> AdminUserDetail:
    try:
        set_admin_user_status(
            db,
            user_id=user_id,
            is_active=request.is_active,
            current_admin_id=current_admin.id,
        )
        return get_admin_user(db, user_id)
    except AdminUserNotFoundError:
        raise _not_found() from None
    except AdminActionConflictError as error:
        raise _conflict(error) from None


@router.patch("/users/{user_id}/role", response_model=AdminUserDetail)
def update_role(
    user_id: UUID,
    request: AdminUserRoleUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
) -> AdminUserDetail:
    try:
        set_admin_user_role(
            db,
            user_id=user_id,
            role=request.role,
            current_admin_id=current_admin.id,
        )
        return get_admin_user(db, user_id)
    except AdminUserNotFoundError:
        raise _not_found() from None
    except AdminActionConflictError as error:
        raise _conflict(error) from None
