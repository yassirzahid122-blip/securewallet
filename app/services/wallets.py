from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Transfer, Wallet
from app.repositories import wallets
from app.security import audit
from app.services.ledger import record_movement


class WalletNotFoundError(Exception):
    """The wallet does not exist, or it belongs to someone else (we don't say which)."""


class WalletAlreadyExistsError(Exception):
    pass


class WalletNotActiveError(Exception):
    pass


@dataclass(frozen=True)
class WalletView:
    wallet: Wallet
    balance: int


@dataclass(frozen=True)
class HistoryItem:
    entry_id: int
    transfer_id: int
    kind: str  # "deposit", "transfer_in" or "transfer_out"
    amount: int  # signed centimes
    counterparty_wallet_id: int | None
    created_at: datetime


def create(session: Session, user_id: int, currency: str) -> WalletView:
    if wallets.get_for_user(session, user_id, currency) is not None:
        raise WalletAlreadyExistsError
    wallet = Wallet(user_id=user_id, currency=currency)
    session.add(wallet)
    try:
        session.flush()  # gives the wallet its id, for the audit entry
        audit.record(session, "wallet.created", user_id, {"wallet_id": wallet.id})
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise WalletAlreadyExistsError from error
    return WalletView(wallet, 0)


def get_owned(session: Session, user_id: int, wallet_id: int) -> Wallet:
    """Return the wallet only if this user owns it.

    Someone else's wallet gets the same answer as a missing one (404), so an attacker
    trying ids one by one cannot even learn which wallets exist.
    """
    wallet = wallets.get(session, wallet_id)
    if wallet is None or wallet.user_id != user_id:
        raise WalletNotFoundError
    return wallet


def view(session: Session, user_id: int, wallet_id: int) -> WalletView:
    wallet = get_owned(session, user_id, wallet_id)
    return WalletView(wallet, wallets.balance(session, wallet.id))


def list_for_user(session: Session, user_id: int) -> list[WalletView]:
    return [
        WalletView(wallet, wallets.balance(session, wallet.id))
        for wallet in wallets.list_for_user(session, user_id)
    ]


def deposit(
    session: Session,
    user_id: int,
    wallet_id: int,
    amount: int,
    before_commit: Callable[[Transfer], None] | None = None,
) -> Transfer:
    """Simulated deposit: money arrives from the system wallet (no real bank here).

    `before_commit` runs inside the transaction, so what it adds (the idempotency key)
    is saved together with the deposit, or not at all.
    """
    wallet = get_owned(session, user_id, wallet_id)
    system_wallet = wallets.get_system_wallet(session, wallet.currency)

    # Lock only the user's wallet. The system wallet is never checked for funds (its
    # balance is allowed to go negative), so locking it would only make every deposit
    # in the app wait in one single queue.
    locked = wallets.lock(session, [wallet.id])[wallet.id]
    if locked.status != "active":
        session.rollback()
        raise WalletNotActiveError

    transfer = record_movement(
        session,
        kind="deposit",
        from_wallet_id=system_wallet.id,
        to_wallet_id=locked.id,
        amount=amount,
    )
    audit.record(
        session,
        "deposit.created",
        user_id,
        {"transfer_id": transfer.id, "wallet_id": locked.id, "amount": amount},
    )
    if before_commit is not None:
        before_commit(transfer)
    session.commit()  # the transfer and both entries are saved together, or not at all
    return transfer


def history(
    session: Session, user_id: int, wallet_id: int, limit: int, offset: int
) -> list[HistoryItem]:
    wallet = get_owned(session, user_id, wallet_id)
    items = []
    for entry_id, transfer_id, amount, kind, from_id, to_id, created_at in wallets.history(
        session, wallet.id, limit, offset
    ):
        if kind == "deposit":
            label, counterparty = "deposit", None
        elif amount < 0:
            label, counterparty = "transfer_out", to_id
        else:
            label, counterparty = "transfer_in", from_id
        items.append(HistoryItem(entry_id, transfer_id, label, amount, counterparty, created_at))
    return items
