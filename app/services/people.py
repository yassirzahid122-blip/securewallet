"""How one user appears to another: a short name, never an email.

Before sending money, a banking app shows whose account a number belongs to ("Wallet
861 belongs to Sara B."), so a typo in the number is caught before the money leaves.
UK banks call this Confirmation of Payee. Showing only the first name and an initial is
enough to recognise someone you know, and too little to look up a stranger.
"""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, Wallet


def short_name(full_name: str | None) -> str | None:
    """'Sara Bennani' -> 'Sara B.', 'Sara' -> 'Sara', no name -> None."""
    if not full_name:
        return None
    first, *rest = full_name.split()
    return f"{first} {rest[-1][0].upper()}." if rest else first


def names_for_wallets(session: Session, wallet_ids: Iterable[int]) -> dict[int, str | None]:
    """The short owner name of each wallet, in one query (no query per history row)."""
    ids = set(wallet_ids)
    if not ids:
        return {}
    rows = session.execute(
        select(Wallet.id, User.full_name)
        .join(User, User.id == Wallet.user_id)
        .where(Wallet.id.in_(ids))
    ).all()
    return {wallet_id: short_name(full_name) for wallet_id, full_name in rows}


def names_for_users(session: Session, user_ids: Iterable[int]) -> dict[int, str | None]:
    """The short name of each user, in one query."""
    ids = set(user_ids)
    if not ids:
        return {}
    rows = session.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all()
    return {user_id: short_name(full_name) for user_id, full_name in rows}
