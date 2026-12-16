"""Two-factor setup, and checking a code for a login or a large transfer."""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models import User
from app.security import audit, totp
from app.security.passwords import verify_password


class TwoFactorAlreadyEnabledError(Exception):
    pass


class TwoFactorNotEnabledError(Exception):
    pass


class TwoFactorNotStartedError(Exception):
    """Enable was called before setup created a secret."""


class InvalidCodeError(Exception):
    """Wrong, expired or already used code."""


class WrongPasswordError(Exception):
    pass


@dataclass(frozen=True)
class Setup:
    secret: str
    otpauth_uri: str
    qr_code_svg: str


def _lock_user(session: Session, user_id: int) -> User:
    # FOR UPDATE: two requests using the same code at the same moment run one after the
    # other here, so the second one sees the first one's totp_last_step and is refused.
    user = session.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise InvalidCodeError
    return user


def _accept_code(user: User, code: str) -> None:
    if user.totp_secret is None:
        raise InvalidCodeError
    step = totp.matching_step(totp.decrypt_secret(user.totp_secret), code)
    if step is None:
        raise InvalidCodeError
    if user.totp_last_step is not None and step <= user.totp_last_step:
        raise InvalidCodeError  # already used: a code works only once
    user.totp_last_step = step


def start_setup(session: Session, user_id: int) -> Setup:
    """Create a new secret. 2FA stays off until enable() gets a first valid code."""
    try:
        user = _lock_user(session, user_id)
        if user.two_factor_enabled:
            raise TwoFactorAlreadyEnabledError
        secret = totp.new_secret()
        user.totp_secret = totp.encrypt_secret(secret)
        user.totp_last_step = None
        audit.record(session, "two_factor.setup_started", user_id)
    except Exception:
        session.rollback()
        raise
    session.commit()
    uri = totp.provisioning_uri(secret, user.email)
    return Setup(secret=secret, otpauth_uri=uri, qr_code_svg=totp.qr_code_svg(uri))


def enable(session: Session, user_id: int, code: str) -> None:
    """Turn 2FA on, once a code proves the user's app holds the secret.

    Without this step, a user who scanned nothing (or the wrong QR code) would be locked
    out of their account at the next login.
    """
    try:
        user = _lock_user(session, user_id)
        if user.two_factor_enabled:
            raise TwoFactorAlreadyEnabledError
        if user.totp_secret is None:
            raise TwoFactorNotStartedError
        _accept_code(user, code)
        user.totp_enabled_at = datetime.now(UTC)
        audit.record(session, "two_factor.enabled", user_id)
    except Exception:
        session.rollback()
        raise
    session.commit()


def disable(session: Session, user_id: int, password: str, code: str) -> None:
    """Turn 2FA off. Needs the password and a code, so a stolen access token is not enough."""
    try:
        user = _lock_user(session, user_id)
        if not user.two_factor_enabled:
            raise TwoFactorNotEnabledError
        if not verify_password(password, user.password_hash):
            raise WrongPasswordError
        _accept_code(user, code)
        user.totp_secret = None
        user.totp_enabled_at = None
        user.totp_last_step = None
        audit.record(session, "two_factor.disabled", user_id)
    except (WrongPasswordError, InvalidCodeError):
        session.rollback()
        # Someone holding the session tried to switch 2FA off and failed: worth a record.
        audit.record(session, "two_factor.disable_failed", user_id)
        session.commit()
        raise
    except Exception:
        session.rollback()
        raise
    session.commit()


def check_code(session: Session, user_id: int, code: str) -> None:
    """Accept a code for a user with 2FA on, or raise InvalidCodeError.

    It does not commit: the used step is saved in the caller's transaction, together with
    what the code allowed (the tokens of a login, or a transfer). If that fails and rolls
    back, the code was not spent and the user can try again with it.
    """
    try:
        user = _lock_user(session, user_id)
        if not user.two_factor_enabled:
            raise InvalidCodeError
        _accept_code(user, code)
    except Exception:
        session.rollback()
        raise
