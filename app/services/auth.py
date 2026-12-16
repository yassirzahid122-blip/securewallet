from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import RefreshToken, User
from app.repositories import users
from app.security.passwords import hash_password, verify_against_dummy, verify_password
from app.security.tokens import (
    PASSWORD_AND_OTP,
    PASSWORD_ONLY,
    InvalidTokenError,
    create_access_token,
    create_mfa_token,
    decode_mfa_token,
    hash_refresh_token,
    new_refresh_token,
)
from app.services import two_factor


class EmailAlreadyRegisteredError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class InvalidRefreshTokenError(Exception):
    pass


class InvalidTwoFactorLoginError(Exception):
    """Bad or expired MFA token, or a wrong code, at the second login step."""


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_in: int  # seconds until the access token expires


@dataclass(frozen=True)
class TwoFactorChallenge:
    """The password was right; now the user must send a code with this token."""

    mfa_token: str
    expires_in: int


def register(session: Session, email: str, password: str) -> User:
    if users.get_by_email(session, email) is not None:
        raise EmailAlreadyRegisteredError
    user = User(email=email, password_hash=hash_password(password))
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        # Two sign-ups with the same email at the same moment: the unique index wins.
        session.rollback()
        raise EmailAlreadyRegisteredError from error
    return user


def login(session: Session, email: str, password: str) -> Tokens | TwoFactorChallenge:
    user = users.get_by_email(session, email)
    if user is None:
        verify_against_dummy(password)
        raise InvalidCredentialsError
    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError
    # The same error for both cases, so the answer does not say whether the email exists.

    if user.two_factor_enabled:
        # No real tokens yet: a stolen password alone must not open the account.
        return TwoFactorChallenge(
            mfa_token=create_mfa_token(user.id),
            expires_in=get_settings().mfa_token_minutes * 60,
        )
    return _issue_tokens(session, user.id, PASSWORD_ONLY)


def login_with_code(session: Session, mfa_token: str, code: str) -> Tokens:
    """Second login step: the MFA token from the password step, plus a 2FA code."""
    try:
        user_id = decode_mfa_token(mfa_token)
        two_factor.check_code(session, user_id, code)
    except (InvalidTokenError, two_factor.InvalidCodeError):
        raise InvalidTwoFactorLoginError from None
    # The used code step and the new refresh token are committed together.
    return _issue_tokens(session, user_id, PASSWORD_AND_OTP)


def _issue_tokens(session: Session, user_id: int, amr: tuple[str, ...]) -> Tokens:
    refresh_token = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days),
        )
    )
    session.commit()
    return Tokens(create_access_token(user_id, amr), refresh_token, access_token_seconds())


def refresh(session: Session, refresh_token: str) -> str:
    """Return a new access token for a valid, unrevoked, unexpired refresh token."""
    stored = users.get_active_refresh_token(
        session, hash_refresh_token(refresh_token), datetime.now(UTC)
    )
    if stored is None:
        raise InvalidRefreshTokenError
    # Rotation (a new refresh token each time) and revocation on logout come in Phase 3.
    return create_access_token(stored.user_id)


def access_token_seconds() -> int:
    return get_settings().access_token_minutes * 60
