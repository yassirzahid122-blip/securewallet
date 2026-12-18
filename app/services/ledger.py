"""The double-entry ledger: the only place in the app that writes ledger rows.

Keeping this in one small module means the two rules below are enforced in one place:
  1. every movement writes exactly two entries, -amount and +amount, that sum to 0;
  2. amounts are whole, positive centimes, between two different wallets.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import LedgerEntry, Transfer


def entries_for(from_wallet_id: int, to_wallet_id: int, amount: int) -> list[tuple[int, int]]:
    """Return the (wallet_id, signed amount) pairs for moving `amount` centimes."""
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise ValueError("amount must be a positive whole number of centimes")
    if from_wallet_id == to_wallet_id:
        raise ValueError("cannot move money from a wallet to itself")
    return [(from_wallet_id, -amount), (to_wallet_id, amount)]


def record_movement(
    session: Session,
    *,
    kind: str,
    from_wallet_id: int,
    to_wallet_id: int,
    amount: int,
    note: str | None = None,
    at: datetime | None = None,
) -> Transfer:
    """Add a transfer and its two ledger entries to the session (the caller commits).

    The caller must already hold the locks it needs on the wallets involved.

    `at` is for the demo seed only, to spread its history over past months. No API route
    passes it, so a client can never backdate a payment; left out, the database's clock
    sets the time.
    """
    transfer = Transfer(
        kind=kind,
        from_wallet_id=from_wallet_id,
        to_wallet_id=to_wallet_id,
        amount=amount,
        note=note,
    )
    if at is not None:
        transfer.created_at = at
    session.add(transfer)
    session.flush()  # gets transfer.id from the database for the entries below

    for wallet_id, signed_amount in entries_for(from_wallet_id, to_wallet_id, amount):
        entry = LedgerEntry(wallet_id=wallet_id, transfer_id=transfer.id, amount=signed_amount)
        if at is not None:
            entry.created_at = at
        session.add(entry)
    return transfer
