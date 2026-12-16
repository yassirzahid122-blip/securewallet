from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.rate_limits import limit_login, limit_two_factor_login
from app.schemas.auth import (
    AccessTokenResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    TwoFactorChallengeResponse,
    TwoFactorLoginRequest,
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


@router.post("/login", dependencies=[Depends(limit_login)])
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], session: SessionDep
) -> TokenResponse | TwoFactorChallengeResponse:
    """Log in with the email in the `username` field (OAuth2 form, used by Swagger).

    With 2FA on, the answer is a challenge instead of tokens: send its `mfa_token` and a
    code from your authenticator app to `POST /auth/login/2fa`.
    """
    try:
        result = auth.login(session, form.username.lower(), form.password)
    except auth.InvalidCredentialsError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "invalid_credentials",
            "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    if isinstance(result, auth.TwoFactorChallenge):
        return TwoFactorChallengeResponse(mfa_token=result.mfa_token, expires_in=result.expires_in)
    return _token_response(result)


@router.post("/login/2fa", dependencies=[Depends(limit_two_factor_login)])
def login_two_factor(body: TwoFactorLoginRequest, session: SessionDep) -> TokenResponse:
    """Second login step for users with 2FA on."""
    try:
        tokens = auth.login_with_code(session, body.mfa_token, body.code)
    except auth.InvalidTwoFactorLoginError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "invalid_two_factor_code",
            "Invalid or expired code",
        ) from None
    return _token_response(tokens)


def _token_response(tokens: auth.Tokens) -> TokenResponse:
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
