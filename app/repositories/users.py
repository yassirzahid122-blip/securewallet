from datetime import datetime, timedelta

from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import RefreshToken, User


def get_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


def get_by_id(session: Session, user_id: int) -> User | None:
    return session.get(User, user_id)


def rotate_refresh_token(session: Session, token_hash: str, now: datetime) -> RefreshToken | None:
    """Revoke a valid refresh token and return it, in one atomic UPDATE.

    "Find it, then revoke it" in two steps would let two requests with the same token
    both find it valid and both get new tokens. With one UPDATE ... WHERE revoked_at IS
    NULL, PostgreSQL lets only one of them change the row; the other changes nothing.
    """
    return session.scalars(
        update(RefreshToken)
        .where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
        .values(revoked_at=now, revoked_reason="rotated")
        .returning(RefreshToken)
    ).one_or_none()


def find_refresh_token(session: Session, token_hash: str) -> RefreshToken | None:
    return session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))


def revoke_refresh_token(
    session: Session, user_id: int, token_hash: str, now: datetime, reason: str
) -> None:
    # The user_id condition: nobody can revoke a token that isn't theirs.
    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now, revoked_reason=reason)
    )


def revoke_all_refresh_tokens(session: Session, user_id: int, now: datetime, reason: str) -> None:
    session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now, revoked_reason=reason)
    )


def end_all_sessions(session: Session, user_id: int, now: datetime, reason: str) -> None:
    """Revoke every refresh token and invalidate every access token of the user."""
    revoke_all_refresh_tokens(session, user_id, now, reason)
    session.execute(
        update(User).where(User.id == user_id).values(token_version=User.token_version + 1)
    )


def record_failed_login(session: Session, user_id: int, now: datetime) -> bool:
    """Count one wrong password or code; the one that reaches the limit locks the account.

    A single UPDATE that does the arithmetic in PostgreSQL, rather than reading the count
    in Python and writing it back: with parallel attempts, a read-then-write would let
    two requests read 3 and both write 4, losing a failure. Here each UPDATE waits for
    the row and works on the latest value. Returns True if this failure locked the account.
    """
    settings = get_settings()
    reaches_limit = User.failed_logins + 1 >= settings.max_failed_logins
    new_count = session.scalar(
        update(User)
        .where(User.id == user_id)
        .values(
            # Both values are computed from the row as it was, so they always agree.
            failed_logins=case((reaches_limit, 0), else_=User.failed_logins + 1),
            locked_until=case(
                (reaches_limit, now + timedelta(minutes=settings.lockout_minutes)),
                else_=User.locked_until,
            ),
        )
        .returning(User.failed_logins)
    )
    return new_count == 0  # the count restarts at 0 exactly when the lock is set


def is_locked(user: User, now: datetime) -> bool:
    return user.locked_until is not None and user.locked_until > now
