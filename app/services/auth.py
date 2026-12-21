import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import metrics
from app.config import get_settings
from app.models import RefreshToken, User
from app.repositories import users
from app.security import audit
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
from app.services import devices, two_factor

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


def register(session: Session, email: str, password: str, full_name: str | None = None) -> User:
    if users.get_by_email(session, email) is not None:
        raise EmailAlreadyRegisteredError
    user = User(email=email, password_hash=hash_password(password), full_name=full_name)
    session.add(user)
    try:
        session.flush()  # gives the user its id, for the audit entry
        audit.record(session, "user.registered", user.id)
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
        audit.record(session, "login.failed", None, {"email": email, "reason": "unknown_email"})
        session.commit()
        metrics.SECURITY_EVENTS.labels("login_failed").inc()
        raise InvalidCredentialsError
    password_ok = verify_password(password, user.password_hash)
    # The lock is checked after hashing, so a locked account answers just as slowly.
    if users.is_locked(user, now):
        audit.record(session, "login.refused_locked", user.id)
        session.commit()
        raise AccountLockedError  # even with the right password
    if not password_ok:
        _count_failure(session, user.id, now, "login.failed", "wrong_password")
        raise InvalidCredentialsError
    # The same error for every case, so the answer does not say whether the email exists.

    if user.two_factor_enabled:
        # No real tokens yet: a stolen password alone must not open the account. And the
        # failure count is reset only after the code, or someone with the password could
        # reset it by logging in again, and guess codes without ever being locked out.
        audit.record(session, "login.password_verified", user.id)
        session.commit()
        return TwoFactorChallenge(
            mfa_token=create_mfa_token(user.id),
            expires_in=get_settings().mfa_token_minutes * 60,
        )
    user.failed_logins = 0
    audit.record(session, "login.succeeded", user.id, {"amr": list(PASSWORD_ONLY)})
    devices.record_login(session, user.id)
    return _issue_tokens(session, user, PASSWORD_ONLY)


def _count_failure(session: Session, user_id: int, now: datetime, action: str, reason: str) -> None:
    locked_now = users.record_failed_login(session, user_id, now)
    audit.record(session, action, user_id, {"reason": reason})
    if locked_now:
        audit.record(session, "account.locked", user_id)
    session.commit()
    metrics.SECURITY_EVENTS.labels(action.replace(".", "_")).inc()
    if locked_now:
        metrics.SECURITY_EVENTS.labels("account_locked").inc()


def login_with_code(session: Session, mfa_token: str, code: str) -> Tokens:
    """Second login step: the MFA token from the password step, plus a 2FA code."""
    now = datetime.now(UTC)
    try:
        user_id = decode_mfa_token(mfa_token)
    except InvalidTokenError:
        raise InvalidTwoFactorLoginError from None
    user = users.get_by_id(session, user_id)
    if user is None:
        raise InvalidTwoFactorLoginError
    if users.is_locked(user, now):
        audit.record(session, "login.refused_locked", user_id)
        session.commit()
        raise InvalidTwoFactorLoginError
    try:
        two_factor.check_code(session, user_id, code)
    except two_factor.InvalidCodeError:
        # Wrong codes count toward the lockout like wrong passwords: 6 digits are only a
        # million choices, so unlimited guesses would find one.
        _count_failure(session, user_id, now, "login.failed", "wrong_two_factor_code")
        raise InvalidTwoFactorLoginError from None
    user.failed_logins = 0
    audit.record(session, "login.succeeded", user_id, {"amr": list(PASSWORD_AND_OTP)})
    devices.record_login(session, user_id)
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
            audit.record(session, "token.reuse_detected", old.user_id)
            session.commit()
            metrics.SECURITY_EVENTS.labels("refresh_token_reused").inc()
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
        audit.record(session, "logout.all_devices", user_id)
    elif refresh_token is not None:
        users.revoke_refresh_token(
            session, user_id, hash_refresh_token(refresh_token), now, "logout"
        )
        audit.record(session, "logout", user_id)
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
        # Guesses count toward the lockout.
        _count_failure(session, user_id, now, "password.change_failed", "wrong_password")
        raise WrongPasswordError
    if user.two_factor_enabled:
        if code is None:
            session.rollback()
            raise TwoFactorCodeRequiredError
        try:
            two_factor.check_code(session, user_id, code)
        except two_factor.InvalidCodeError:
            audit.record(session, "password.change_failed", user_id, {"reason": "wrong_code"})
            session.commit()
            raise InvalidTwoFactorCodeError from None
    user.password_hash = hash_password(new_password)
    # Whoever had the old password may hold sessions: they all end with it.
    users.end_all_sessions(session, user_id, now, "password_change")
    audit.record(session, "password.changed", user_id)
    session.commit()


def update_profile(session: Session, user_id: int, full_name: str) -> User:
    user = session.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise LookupError(user_id)
    user.full_name = full_name
    audit.record(session, "profile.updated", user_id)
    session.commit()
    return user


def access_token_seconds() -> int:
    return get_settings().access_token_minutes * 60
