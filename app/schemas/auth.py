from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.text import FullName

# Six digits, as authenticator apps show them.
TotpCode = Annotated[str, Field(pattern=r"^[0-9]{6}$")]


class RegisterRequest(BaseModel):
    email: EmailStr
    # Long passwords beat complex short ones; 128 caps the work Argon2 does per request.
    password: str = Field(min_length=12, max_length=128)
    full_name: FullName | None = None

    @field_validator("email")
    @classmethod
    def lower_case_email(cls, value: str) -> str:
        return value.lower()


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str | None
    two_factor_enabled: bool
    # Lets a frontend show the admin page. It reveals nothing new: the user can already
    # call /admin routes and see the 403. The routes themselves still check the role.
    is_admin: bool
    # "user", "support" or "admin": support staff see only the messages part of the bank's
    # pages. Like is_admin, it decides what the web app shows; the routes check it again.
    role: str


class ActivityOut(BaseModel):
    """One of your own security events: a sign-in, a failed try, a password change..."""

    model_config = ConfigDict(from_attributes=True)

    action: str
    created_at: datetime
    ip: str | None
    user_agent: str | None


class ProfileUpdate(BaseModel):
    full_name: FullName


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = Field(
        description="None when it was set in an HttpOnly cookie instead (X-Session-Cookie)"
    )
    token_type: str = "bearer"  # noqa: S105  # the OAuth2 token kind, not a secret
    expires_in: int


class RefreshRequest(BaseModel):
    # Left out in cookie mode, where the token comes from the cookie.
    refresh_token: str | None = Field(default=None, min_length=1, max_length=200)


class LogoutRequest(BaseModel):
    # The refresh token of this device. Or all_devices=true to end every session.
    refresh_token: str | None = Field(default=None, min_length=1, max_length=200)
    all_devices: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)
    code: TotpCode | None = None  # required when 2FA is on


class TwoFactorChallengeResponse(BaseModel):
    """Returned by /auth/login when the user has 2FA on: send a code to /auth/login/2fa."""

    two_factor_required: Literal[True] = True
    mfa_token: str
    expires_in: int


class TwoFactorLoginRequest(BaseModel):
    mfa_token: str = Field(min_length=1, max_length=1000)
    code: TotpCode


class TwoFactorSetupResponse(BaseModel):
    secret: str  # for typing into the app by hand when the QR code can't be scanned
    otpauth_uri: str
    qr_code_svg: str


class TwoFactorCodeRequest(BaseModel):
    code: TotpCode


class TwoFactorDisableRequest(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    code: TotpCode
