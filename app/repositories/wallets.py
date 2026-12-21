from collections.abc import Iterable, Sequence
from datetime import datetime

from sqlalchemy import Row, func, select
from sqlalchemy.orm import Session, aliased

from app.models import LedgerEntry, Transfer, Wallet


def get(session: Session, wallet_id: int) -> Wallet | None:
    return session.get(Wallet, wallet_id)


def list_for_user(session: Session, user_id: int) -> Sequence[Wallet]:
    return session.scalars(
        select(Wallet).where(Wallet.user_id == user_id).order_by(Wallet.id)
    ).all()


def get_system_wallet(session: Session, currency: str) -> Wallet:
    return session.scalars(
        select(Wallet).where(Wallet.kind == "system", Wallet.currency == currency)
    ).one()


def lock(session: Session, wallet_ids: Iterable[int]) -> dict[int, Wallet]:
    """Lock wallet rows with SELECT ... FOR UPDATE, always lowest id first.

    A locked row cannot be locked by another transaction until ours commits or rolls back,
    so two payments from the same wallet run one after the other, never interleaved.

    The fixed order prevents deadlocks: if transfer 1 locked A then B while transfer 2
    locked B then A, each could end up waiting for the other forever. When everyone locks
    in id order, one of them always gets both rows first and the other simply waits.
    """
    locked: dict[int, Wallet] = {}
    for wallet_id in sorted(set(wallet_ids)):
        wallet = session.scalar(
            select(Wallet)
            .where(Wallet.id == wallet_id)
            .with_for_update()
            # Reload the row as it is now that we hold the lock, not a stale cached copy.
            .execution_options(populate_existing=True)
        )
        if wallet is not None:
            locked[wallet_id] = wallet
    return locked


def balance(session: Session, wallet_id: int) -> int:
    """The balance is the sum of the wallet's ledger entries: the ledger is the truth."""
    total = session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.wallet_id == wallet_id
        )
    )
    return int(total or 0)


def sent_to_others_since(session: Session, wallet: Wallet, since: datetime) -> int:
    """Centimes this wallet sent to other people's wallets since `since`.

    Transfers to the owner's own accounts are left out: moving money to your savings
    isn't spending it.
    """
    destination = aliased(Wallet)
    total = session.scalar(
        select(func.coalesce(func.sum(Transfer.amount), 0))
        .join(destination, destination.id == Transfer.to_wallet_id)
        .where(
            Transfer.from_wallet_id == wallet.id,
            Transfer.kind == "transfer",
            Transfer.created_at >= since,
            destination.user_id != wallet.user_id,
        )
    )
    return int(total or 0)


def history(
    session: Session, wallet_id: int, limit: int, offset: int
) -> Sequence[Row[int, int, int, str, int, int, str | None, datetime]]:
    """The wallet's ledger entries with their transfer, newest first."""
    return session.execute(
        select(
            LedgerEntry.id,
            LedgerEntry.transfer_id,
            LedgerEntry.amount,
            Transfer.kind,
            Transfer.from_wallet_id,
            Transfer.to_wallet_id,
            Transfer.note,
            LedgerEntry.created_at,
        )
        .join(Transfer, Transfer.id == LedgerEntry.transfer_id)
        .where(LedgerEntry.wallet_id == wallet_id)
        .order_by(LedgerEntry.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
