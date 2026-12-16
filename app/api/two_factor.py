from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.schemas.auth import (
    TwoFactorCodeRequest,
    TwoFactorDisableRequest,
    TwoFactorSetupResponse,
)
from app.services import two_factor

router = APIRouter(prefix="/auth/2fa", tags=["two-factor"])


def _already_enabled() -> ApiError:
    return ApiError(status.HTTP_409_CONFLICT, "two_factor_already_enabled", "2FA is already on")


def _invalid_code() -> ApiError:
    return ApiError(status.HTTP_401_UNAUTHORIZED, "invalid_two_factor_code", "Invalid code")


@router.post("/setup")
def setup(user: CurrentUser, session: SessionDep, response: Response) -> TwoFactorSetupResponse:
    """Start 2FA: scan the QR code with an authenticator app, then call `/enable`."""
    try:
        result = two_factor.start_setup(session, user.id)
    except two_factor.TwoFactorAlreadyEnabledError:
        raise _already_enabled() from None
    # The secret is in this answer: browsers and proxies must not keep a copy of it.
    response.headers["Cache-Control"] = "no-store"
    return TwoFactorSetupResponse(
        secret=result.secret, otpauth_uri=result.otpauth_uri, qr_code_svg=result.qr_code_svg
    )


@router.post("/enable", status_code=status.HTTP_204_NO_CONTENT)
def enable(body: TwoFactorCodeRequest, user: CurrentUser, session: SessionDep) -> None:
    """Turn 2FA on with a first code from the app."""
    try:
        two_factor.enable(session, user.id, body.code)
    except two_factor.TwoFactorAlreadyEnabledError:
        raise _already_enabled() from None
    except two_factor.TwoFactorNotStartedError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "two_factor_not_started", "Call /auth/2fa/setup first"
        ) from None
    except two_factor.InvalidCodeError:
        raise _invalid_code() from None


@router.post("/disable", status_code=status.HTTP_204_NO_CONTENT)
def disable(body: TwoFactorDisableRequest, user: CurrentUser, session: SessionDep) -> None:
    """Turn 2FA off. Needs the password and a current code."""
    try:
        two_factor.disable(session, user.id, body.password, body.code)
    except two_factor.TwoFactorNotEnabledError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "two_factor_not_enabled", "2FA is not on"
        ) from None
    except (two_factor.WrongPasswordError, two_factor.InvalidCodeError):
        # One answer for both, so the endpoint can't be used to test passwords alone.
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "invalid_credentials",
            "Incorrect password or code",
        ) from None
