"""Access tokens (JWT), the short 2FA step token, and refresh tokens.

- The access token is a signed JWT that lives 15 minutes. The API trusts it without a
  database lookup, so it must be short-lived: a stolen one is useless soon after.
- The MFA token proves the password was right, and is only good for sending the 2FA code
  within 5 minutes. It cannot be used as an access token: its `type` is different.
- The refresh token is a long random string that lives 7 days and is stored in the
  database, so it can be revoked. It is only used to get a new access token.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.config import get_settings

ALGORITHM = "HS256"

# "amr" (authentication methods, RFC 8176) records how the user proved who they are:
# "pwd" for a password, "otp" for a one-time code. Endpoints can then demand both.
PASSWORD_ONLY = ("pwd",)
PASSWORD_AND_OTP = ("pwd", "otp")


class InvalidTokenError(Exception):
    """The token is missing, malformed, expired, badly signed or of the wrong type."""


@dataclass(frozen=True)
class AccessClaims:
    user_id: int
    amr: tuple[str, ...]
    # Must equal the user's token_version. Raising that number in the database (password
    # change, stolen refresh token) makes every access token issued before it invalid.
    token_version: int
    # When the token stops working (the "exp" claim). The live event stream closes then.
    expires_at: datetime | None = None

    @property
    def used_two_factor(self) -> bool:
        return "otp" in self.amr


def _encode(payload: dict[str, Any]) -> str:
    return jwt.encode(payload, get_settings().jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def _decode(token: str, expected_type: str) -> dict[str, Any]:
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            # Fixing the algorithm stops the "alg: none" and algorithm-swap attacks.
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.InvalidTokenError as error:
        raise InvalidTokenError(str(error)) from error
    # Each kind of token works in one place only: an MFA token is not an access token.
    if payload["type"] != expected_type:
        raise InvalidTokenError(f"not an {expected_type} token")
    return payload


def _user_id(payload: dict[str, Any]) -> int:
    try:
        return int(payload["sub"])
    except ValueError as error:
        raise InvalidTokenError("bad subject") from error


def create_access_token(
    user_id: int,
    amr: tuple[str, ...] = PASSWORD_ONLY,
    token_version: int = 0,
    now: datetime | None = None,
) -> str:
    issued_at = now or datetime.now(UTC)
    return _encode(
        {
            "sub": str(user_id),
            "type": "access",
            "amr": list(amr),
            "ver": token_version,
            "iat": issued_at,
            "exp": issued_at + timedelta(minutes=get_settings().access_token_minutes),
            "jti": uuid.uuid4().hex,
        }
    )


def decode_access_token(token: str) -> AccessClaims:
    """Return the claims of a valid access token, or raise InvalidTokenError."""
    payload = _decode(token, "access")
    amr = payload.get("amr", list(PASSWORD_ONLY))
    if not isinstance(amr, list) or not all(isinstance(method, str) for method in amr):
        raise InvalidTokenError("bad amr")
    version = payload.get("ver", 0)
    if not isinstance(version, int):
        raise InvalidTokenError("bad version")
    return AccessClaims(
        user_id=_user_id(payload),
        amr=tuple(amr),
        token_version=version,
        expires_at=datetime.fromtimestamp(payload["exp"], UTC),
    )


def create_mfa_token(user_id: int, now: datetime | None = None) -> str:
    issued_at = now or datetime.now(UTC)
    return _encode(
        {
            "sub": str(user_id),
            "type": "mfa",
            "iat": issued_at,
            "exp": issued_at + timedelta(minutes=get_settings().mfa_token_minutes),
        }
    )


def decode_mfa_token(token: str) -> int:
    """Return the user id inside a valid MFA token, or raise InvalidTokenError."""
    return _user_id(_decode(token, "mfa"))


def new_refresh_token() -> str:
    # 32 random bytes from the OS's secure generator: impossible to guess.
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    # SHA-256 (fast) is enough here, unlike for passwords: the token is already 256 random
    # bits, so there is nothing to brute-force, and a fast hash lets us look it up directly.
    return hashlib.sha256(token.encode()).hexdigest()
