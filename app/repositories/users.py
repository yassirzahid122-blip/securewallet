from datetime import datetime, timedelta

from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import RefreshToken, User


def get_by_email(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email))


def get_by_id(session: Session, user_id: int) -> User | None:
    return session.get(User, user_id)


def get_active_refresh_token(
    session: Session, token_hash: str, now: datetime
) -> RefreshToken | None:
    return session.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
    )


def record_failed_login(session: Session, user_id: int, now: datetime) -> None:
    """Count one wrong password or code; the one that reaches the limit locks the account.

    A single UPDATE that does the arithmetic in PostgreSQL, rather than reading the count
    in Python and writing it back: with parallel attempts, a read-then-write would let
    two requests read 3 and both write 4, losing a failure. Here each UPDATE waits for
    the row and works on the latest value.
    """
    settings = get_settings()
    reaches_limit = User.failed_logins + 1 >= settings.max_failed_logins
    session.execute(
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
    )


def is_locked(user: User, now: datetime) -> bool:
    return user.locked_until is not None and user.locked_until > now
