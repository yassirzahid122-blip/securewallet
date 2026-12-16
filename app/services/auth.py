import logging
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

log = logging.getLogger(__name__)


class EmailAlreadyRegisteredError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class AccountLockedError(InvalidCredentialsError):
    """Too many failures in a row. The API answers exactly as for a wrong password, so a
    lock doesn't tell an attacker that the email exists."""


class InvalidRefreshTokenError(Exception):
    pass


class RefreshTokenReuseError(InvalidRefreshTokenError):
    """A token that was already rotated came back: a copy of it is in someone's hands."""


class WrongPasswordError(Exception):
    pass


class TwoFactorCodeRequiredError(Exception):
    pass


class InvalidTwoFactorCodeError(Exception):
    pass


class InvalidTwoFactorLoginError(Exception):
    """Bad or expired MFA token, a wrong code, or a locked account, at the second step."""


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
    now = datetime.now(UTC)
    user = users.get_by_email(session, email)
    if user is None:
        verify_against_dummy(password)
        raise InvalidCredentialsError
    password_ok = verify_password(password, user.password_hash)
    # The lock is checked after hashing, so a locked account answers just as slowly.
    if users.is_locked(user, now):
        raise AccountLockedError  # even with the right password
    if not password_ok:
        users.record_failed_login(session, user.id, now)
        session.commit()
        raise InvalidCredentialsError
    # The same error for every case, so the answer does not say whether the email exists.

    if user.two_factor_enabled:
        # Not a full login yet: the failure count is reset only after the code. Otherwise
        # someone with the password could reset it by logging in again, and guess codes
        # without ever being locked out.
        # No real tokens yet: a stolen password alone must not open the account.
        return TwoFactorChallenge(
            mfa_token=create_mfa_token(user.id),
            expires_in=get_settings().mfa_token_minutes * 60,
        )
    user.failed_logins = 0
    return _issue_tokens(session, user, PASSWORD_ONLY)


def login_with_code(session: Session, mfa_token: str, code: str) -> Tokens:
    """Second login step: the MFA token from the password step, plus a 2FA code."""
    now = datetime.now(UTC)
    try:
        user_id = decode_mfa_token(mfa_token)
    except InvalidTokenError:
        raise InvalidTwoFactorLoginError from None
    user = users.get_by_id(session, user_id)
    if user is None or users.is_locked(user, now):
        raise InvalidTwoFactorLoginError
    try:
        two_factor.check_code(session, user_id, code)
    except two_factor.InvalidCodeError:
        # Wrong codes count toward the lockout like wrong passwords: 6 digits are only a
        # million choices, so unlimited guesses would find one.
        users.record_failed_login(session, user_id, now)
        session.commit()
        raise InvalidTwoFactorLoginError from None
    user.failed_logins = 0
    # The used code step, the reset count and the new refresh token are committed together.
    return _issue_tokens(session, user, PASSWORD_AND_OTP)


def _issue_tokens(
    session: Session, user: User, amr: tuple[str, ...], expires_at: datetime | None = None
) -> Tokens:
    refresh_token = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            amr=" ".join(amr),
            expires_at=expires_at
            or datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days),
        )
    )
    session.commit()
    access_token = create_access_token(user.id, amr, user.token_version)
    return Tokens(access_token, refresh_token, access_token_seconds())


def refresh(session: Session, refresh_token: str) -> Tokens:
    """Swap a valid refresh token for a new pair. The old refresh token stops working.

    Rotation means a refresh token is used at most once. If a used one comes back, either
    the user or an attacker has an old copy, and the server can't tell which: so every
    session of that user is ended, and the real user just logs in again.
    """
    now = datetime.now(UTC)
    token_hash = hash_refresh_token(refresh_token)
    stored = users.rotate_refresh_token(session, token_hash, now)
    if stored is None:
        old = users.find_refresh_token(session, token_hash)
        if old is not None and old.revoked_reason == "rotated":
            users.end_all_sessions(session, old.user_id, now, "reuse_detected")
            session.commit()
            log.warning("refresh token reuse detected", extra={"user_id": old.user_id})
            raise RefreshTokenReuseError
        session.rollback()
        raise InvalidRefreshTokenError
    user = users.get_by_id(session, stored.user_id)
    if user is None:
        session.rollback()
        raise InvalidRefreshTokenError
    # The new token keeps the old one's expiry: refreshing can't stretch a login past
    # 7 days, so a stolen chain of tokens dies at the latest when the login would have.
    return _issue_tokens(session, user, tuple(stored.amr.split()), expires_at=stored.expires_at)


def logout(session: Session, user_id: int, refresh_token: str | None, all_devices: bool) -> None:
    now = datetime.now(UTC)
    if all_devices:
        users.end_all_sessions(session, user_id, now, "logout_all")
    elif refresh_token is not None:
        users.revoke_refresh_token(
            session, user_id, hash_refresh_token(refresh_token), now, "logout"
        )
    session.commit()


def change_password(
    session: Session, user_id: int, current_password: str, new_password: str, code: str | None
) -> None:
    """Set a new password and end every session, on every device.

    The current password is required (and a code with 2FA on), so someone holding a
    stolen access token for 15 minutes can't take the account over for good.
    """
    now = datetime.now(UTC)
    user = session.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise WrongPasswordError
    if not verify_password(current_password, user.password_hash):
        users.record_failed_login(session, user_id, now)  # guesses count toward the lockout
        session.commit()
        raise WrongPasswordError
    if user.two_factor_enabled:
        if code is None:
            session.rollback()
            raise TwoFactorCodeRequiredError
        try:
            two_factor.check_code(session, user_id, code)
        except two_factor.InvalidCodeError:
            raise InvalidTwoFactorCodeError from None
    user.password_hash = hash_password(new_password)
    # Whoever had the old password may hold sessions: they all end with it.
    users.end_all_sessions(session, user_id, now, "password_change")
    session.commit()


def access_token_seconds() -> int:
    return get_settings().access_token_minutes * 60
