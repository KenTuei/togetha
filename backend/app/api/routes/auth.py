from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    LogoutResponse,
    RefreshTokenRequest,
    TokenResponse,
    UserCreate,
    UserLogin,
    UserRead,
)
from app.services.auth import (
    DuplicateEmailError,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    authenticate_user,
    refresh_tokens,
    register_user,
    revoke_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register", response_model=UserRead, status_code=status.HTTP_201_CREATED
)
def register(request: UserCreate, db: Session = Depends(get_db)) -> User:
    try:
        return register_user(db, request)
    except DuplicateEmailError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from None


@router.post("/login", response_model=TokenResponse)
def login(request: UserLogin, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        return authenticate_user(db, request).response
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: RefreshTokenRequest, db: Session = Depends(get_db)
) -> TokenResponse:
    try:
        return refresh_tokens(db, request.refresh_token).response
    except InvalidRefreshTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        ) from None


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: RefreshTokenRequest, db: Session = Depends(get_db)
) -> LogoutResponse:
    revoke_refresh_token(db, request.refresh_token)
    return LogoutResponse(
        message="Logged out. Existing access tokens remain valid until they expire."
    )


@router.get("/me", response_model=UserRead)
def current_user(user: User = Depends(get_current_user)) -> User:
    return user
