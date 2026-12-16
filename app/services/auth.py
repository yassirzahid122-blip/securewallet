from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import RefreshToken, User
from app.repositories import users
from app.security.passwords import hash_password, verify_against_dummy, verify_password
from app.security.tokens import create_access_token, hash_refresh_token, new_refresh_token


class EmailAlreadyRegisteredError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


class InvalidRefreshTokenError(Exception):
    pass


@dataclass(frozen=True)
class Tokens:
    access_token: str
    refresh_token: str
    expires_in: int  # seconds until the access token expires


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


def login(session: Session, email: str, password: str) -> Tokens:
    user = users.get_by_email(session, email)
    if user is None:
        verify_against_dummy(password)
        raise InvalidCredentialsError
    if not verify_password(password, user.password_hash):
        raise InvalidCredentialsError
    # The same error for both cases, so the answer does not say whether the email exists.

    refresh_token = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_days),
        )
    )
    session.commit()
    return Tokens(create_access_token(user.id), refresh_token, access_token_seconds())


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
