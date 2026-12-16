from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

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
