from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.schemas.auth import (
    AccessTokenResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, session: SessionDep) -> UserOut:
    try:
        user = auth.register(session, body.email, body.password)
    except auth.EmailAlreadyRegisteredError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "email_taken", "Email already registered"
        ) from None
    return UserOut.model_validate(user)


@router.post("/login")
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], session: SessionDep
) -> TokenResponse:
    """Log in with the email in the `username` field (OAuth2 form, used by Swagger)."""
    try:
        tokens = auth.login(session, form.username.lower(), form.password)
    except auth.InvalidCredentialsError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "invalid_credentials",
            "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
    )


@router.post("/refresh")
def refresh(body: RefreshRequest, session: SessionDep) -> AccessTokenResponse:
    try:
        access_token = auth.refresh(session, body.refresh_token)
    except auth.InvalidRefreshTokenError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED, "invalid_refresh_token", "Invalid refresh token"
        ) from None
    return AccessTokenResponse(access_token=access_token, expires_in=auth.access_token_seconds())


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
