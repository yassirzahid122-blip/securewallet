from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Transfer, User, Wallet
from app.repositories import wallets
from app.security import audit
from app.services import people
from app.services.ledger import record_movement


class WalletNotFoundError(Exception):
    """The wallet does not exist, or it belongs to someone else (we don't say which)."""


# Enough for checking, savings and a few goals; a cap so a script can't open thousands.
MAX_ACCOUNTS = 5


class AccountLimitError(Exception):
    pass


class WalletNotActiveError(Exception):
    pass


class NotSavingsError(Exception):
    pass


class GoalDateError(Exception):
    pass


@dataclass(frozen=True)
class WalletView:
    wallet: Wallet
    balance: int
    daily_limit: int  # most it can send to other people in 24 hours, in centimes
    sent_today: int  # what it sent to other people in the last 24 hours


# The window is the last 24 hours, not "since midnight": no time zone to get wrong, and
# no midnight reset that lets someone send the limit at 23:59 and again at 00:01.
DAILY_WINDOW = timedelta(hours=24)


def daily_limit(wallet: Wallet) -> int:
    return wallet.daily_limit or get_settings().daily_send_limit


def sent_today(session: Session, wallet: Wallet) -> int:
    return wallets.sent_to_others_since(session, wallet, datetime.now(UTC) - DAILY_WINDOW)


def _view(session: Session, wallet: Wallet) -> WalletView:
    balance = wallets.balance(session, wallet.id)
    return WalletView(wallet, balance, daily_limit(wallet), sent_today(session, wallet))


@dataclass(frozen=True)
class HistoryItem:
    entry_id: int
    transfer_id: int
    kind: str  # "deposit", "transfer_in", "transfer_out" or "card_payment"
    amount: int  # signed centimes
    counterparty_wallet_id: int | None
    note: str | None
    counterparty_name: str | None
    created_at: datetime


@dataclass(frozen=True)
class Recipient:
    wallet_id: int
    currency: str
    name: str | None


class RecipientNotFoundError(Exception):
    """No user wallet has this number (the system wallet doesn't count)."""


def create(
    session: Session,
    user_id: int,
    currency: str,
    account_type: str = "checking",
    nickname: str | None = None,
    at: datetime | None = None,  # demo seed only, like ledger.record_movement
) -> WalletView:
    # Lock the user's row first: two "open an account" requests at the same moment would
    # otherwise both count 4 accounts and both open a 5th and 6th. With the lock, the
    # second one waits, then counts 5 and is refused.
    session.get(User, user_id, with_for_update=True)
    if len(wallets.list_for_user(session, user_id)) >= MAX_ACCOUNTS:
        session.rollback()
        raise AccountLimitError
    wallet = Wallet(
        user_id=user_id, currency=currency, account_type=account_type, nickname=nickname
    )
    if at is not None:
        wallet.created_at = at
    session.add(wallet)
    session.flush()  # gives the wallet its id and created_at, for the audit entry
    audit.record(
        session, "wallet.created", user_id, {"wallet_id": wallet.id, "account_type": account_type}
    )
    session.commit()
    return WalletView(wallet, 0, daily_limit(wallet), 0)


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
    return _view(session, get_owned(session, user_id, wallet_id))


def set_goal(
    session: Session, user_id: int, wallet_id: int, amount: int | None, target_on: date | None
) -> WalletView:
    """Set or clear (amount None) the savings goal of one of the user's savings accounts."""
    wallet = get_owned(session, user_id, wallet_id)
    if wallet.account_type != "savings":
        raise NotSavingsError
    if target_on is not None and target_on <= datetime.now(UTC).date():
        raise GoalDateError
    wallet.goal_amount, wallet.goal_on = amount, target_on
    audit.record(
        session, "wallet.goal_set", user_id, {"wallet_id": wallet_id, "goal_amount": amount}
    )
    session.commit()
    return _view(session, wallet)


def list_for_user(session: Session, user_id: int) -> list[WalletView]:
    return [_view(session, wallet) for wallet in wallets.list_for_user(session, user_id)]


def deposit(
    session: Session,
    user_id: int,
    wallet_id: int,
    amount: int,
    before_commit: Callable[[Transfer], None] | None = None,
    note: str | None = None,
    at: datetime | None = None,  # demo seed only, see record_movement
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
        note=note,
        at=at,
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
    rows = []
    for entry_id, transfer_id, amount, kind, from_id, to_id, note, created_at in wallets.history(
        session, wallet.id, limit, offset
    ):
        if kind == "deposit":
            label, counterparty = "deposit", None
        elif kind == "card":
            label, counterparty = "card_payment", None  # the shop is in the note
        elif amount < 0:
            label, counterparty = "transfer_out", to_id
        else:
            label, counterparty = "transfer_in", from_id
        rows.append((entry_id, transfer_id, label, amount, counterparty, note, created_at))
    names = people.names_for_wallets(session, (row[4] for row in rows if row[4] is not None))
    return [
        HistoryItem(
            entry, transfer, label, amount, other, note, names.get(other) if other else None, at
        )
        for entry, transfer, label, amount, other, note, at in rows
    ]


def recipient(session: Session, wallet_id: int) -> Recipient:
    """Who a wallet number belongs to, as shown to someone about to pay it.

    Unlike get_owned, this works on anyone's wallet: that's its purpose. It returns only
    the short name and the currency, never the email, the balance or the status.
    """
    wallet = wallets.get(session, wallet_id)
    if wallet is None or wallet.kind != "user":
        raise RecipientNotFoundError
    name = people.names_for_wallets(session, [wallet.id]).get(wallet.id)
    return Recipient(wallet.id, wallet.currency, name)
