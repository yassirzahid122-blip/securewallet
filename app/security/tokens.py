"""Access tokens (JWT) and refresh tokens.

- The access token is a signed JWT that lives 15 minutes. The API trusts it without a
  database lookup, so it must be short-lived: a stolen one is useless soon after.
- The refresh token is a long random string that lives 7 days and is stored in the
  database, so it can be revoked. It is only used to get a new access token.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings

ALGORITHM = "HS256"


class InvalidTokenError(Exception):
    """The token is missing, malformed, expired, badly signed or of the wrong type."""


def create_access_token(user_id: int, now: datetime | None = None) -> str:
    settings = get_settings()
    issued_at = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        # Marks this as an access token, so another kind of token can never be used here.
        "type": "access",
        "iat": issued_at,
        "exp": issued_at + timedelta(minutes=settings.access_token_minutes),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> int:
    """Return the user id inside a valid access token, or raise InvalidTokenError."""
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            # Fixing the algorithm stops the "alg: none" and algorithm-swap attacks.
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.InvalidTokenError as error:
        raise InvalidTokenError(str(error)) from error

    if payload["type"] != "access":
        raise InvalidTokenError("not an access token")
    try:
        return int(payload["sub"])
    except ValueError as error:
        raise InvalidTokenError("bad subject") from error


def new_refresh_token() -> str:
    # 32 random bytes from the OS's secure generator: impossible to guess.
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    # SHA-256 (fast) is enough here, unlike for passwords: the token is already 256 random
    # bits, so there is nothing to brute-force, and a fast hash lets us look it up directly.
    return hashlib.sha256(token.encode()).hexdigest()
