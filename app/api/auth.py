from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.rate_limits import limit_login, limit_registration, limit_two_factor_login
from app.api.session_cookie import (
    SessionCookieMode,
    clear_refresh_cookie,
    refresh_cookie,
    set_refresh_cookie,
)
from app.schemas.auth import (
    ActivityOut,
    ChangePasswordRequest,
    LogoutRequest,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    TwoFactorChallengeResponse,
    TwoFactorLoginRequest,
    UserOut,
)
from app.services import activity, auth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_registration)],
)
def register(body: RegisterRequest, session: SessionDep) -> UserOut:
    try:
        user = auth.register(session, body.email, body.password, body.full_name)
    except auth.EmailAlreadyRegisteredError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "email_taken", "Email already registered"
        ) from None
    return UserOut.model_validate(user)


@router.post("/login", dependencies=[Depends(limit_login)])
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: SessionDep,
    response: Response,
    cookie_mode: SessionCookieMode = False,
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
    return _token_response(result, response, cookie_mode)


@router.post("/login/2fa", dependencies=[Depends(limit_two_factor_login)])
def login_two_factor(
    body: TwoFactorLoginRequest,
    session: SessionDep,
    response: Response,
    cookie_mode: SessionCookieMode = False,
) -> TokenResponse:
    """Second login step for users with 2FA on."""
    try:
        tokens = auth.login_with_code(session, body.mfa_token, body.code)
    except auth.InvalidTwoFactorLoginError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "invalid_two_factor_code",
            "Invalid or expired code",
        ) from None
    return _token_response(tokens, response, cookie_mode)


def _token_response(tokens: auth.Tokens, response: Response, cookie_mode: bool) -> TokenResponse:
    if cookie_mode:
        set_refresh_cookie(response, tokens.refresh_token)
    return TokenResponse(
        access_token=tokens.access_token,
        refresh_token=None if cookie_mode else tokens.refresh_token,
        expires_in=tokens.expires_in,
    )


@router.post("/refresh")
def refresh(
    request: Request,
    session: SessionDep,
    response: Response,
    body: RefreshRequest | None = None,
    cookie_mode: SessionCookieMode = False,
) -> TokenResponse:
    """Swap a refresh token for a new access token **and a new refresh token**.

    The refresh token sent is used up. Sending it again ends all your sessions, because
    it means a copy of it is somewhere it shouldn't be. With `X-Session-Cookie: true`
    the token is read from the cookie and the new one goes back into it.
    """
    # Each mode reads only its own place: a cookie is never accepted without the header,
    # so its token can't come back in a body.
    token = refresh_cookie(request) if cookie_mode else (body.refresh_token if body else None)
    try:
        if token is None:
            raise auth.InvalidRefreshTokenError
        tokens = auth.refresh(session, token)
    except auth.InvalidRefreshTokenError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED, "invalid_refresh_token", "Invalid refresh token"
        ) from None
    return _token_response(tokens, response, cookie_mode)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    response: Response,
    body: LogoutRequest | None = None,
    cookie_mode: SessionCookieMode = False,
) -> None:
    """End this device's session (its refresh token), or every session with `all_devices`."""
    body = body or LogoutRequest()
    token = refresh_cookie(request) if cookie_mode else body.refresh_token
    auth.logout(session, user.id, token, body.all_devices)
    if cookie_mode:
        clear_refresh_cookie(response)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(body: ChangePasswordRequest, user: CurrentUser, session: SessionDep) -> None:
    """Change your password. Every session ends, so you log in again with the new one."""
    try:
        auth.change_password(session, user.id, body.current_password, body.new_password, body.code)
    except auth.WrongPasswordError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED, "invalid_credentials", "Incorrect password"
        ) from None
    except auth.TwoFactorCodeRequiredError:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "two_factor_code_required",
            "2FA is on: send a current code too",
        ) from None
    except auth.InvalidTwoFactorCodeError:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED, "invalid_two_factor_code", "Invalid code"
        ) from None


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("/me")
def update_me(body: ProfileUpdate, user: CurrentUser, session: SessionDep) -> UserOut:
    """Set your name. Others see only its short form ("Sara B.") when they pay you."""
    return UserOut.model_validate(auth.update_profile(session, user.id, body.full_name))


@router.get("/activity")
def my_activity(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[ActivityOut]:
    """Your recent sign-ins and security changes, newest first, from the audit log."""
    return [ActivityOut.model_validate(entry) for entry in activity.recent(session, user.id, limit)]
