"""Money transfers between two user wallets."""

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from app import metrics
from app.models import Transfer
from app.repositories import wallets as wallet_repo
from app.security import audit
from app.services import events, fraud, people, wallets
from app.services.ledger import record_movement

log = logging.getLogger(__name__)


class SameWalletError(Exception):
    pass


class RecipientNotFoundError(Exception):
    pass


class CurrencyMismatchError(Exception):
    pass


class InsufficientFundsError(Exception):
    pass


class DailyLimitError(Exception):
    def __init__(self, limit: int, remaining: int) -> None:
        super().__init__(limit, remaining)
        self.limit = limit
        self.remaining = remaining


def transfer(
    session: Session,
    user_id: int,
    from_wallet_id: int,
    to_wallet_id: int,
    amount: int,
    before_commit: Callable[[Transfer], None] | None = None,
    note: str | None = None,
    at: datetime | None = None,  # demo seed only, see record_movement
    notify_recipient: bool = True,
) -> Transfer:
    """Move `amount` centimes from one of the user's wallets to another user wallet.

    Everything happens in one database transaction: the transfer row, its two ledger
    entries and whatever `before_commit` adds (the idempotency key) are saved together,
    or not at all.
    """
    if from_wallet_id == to_wallet_id:
        raise SameWalletError

    # 1. The user may only spend from a wallet they own (404 otherwise, see get_owned).
    wallets.get_owned(session, user_id, from_wallet_id)

    # 2. Money can only go to a user wallet. Sending to the system wallet would be a
    #    withdrawal in disguise.
    recipient = wallet_repo.get(session, to_wallet_id)
    if recipient is None or recipient.kind != "user":
        raise RecipientNotFoundError

    # 3. Lock both wallets, lowest id first (see wallet_repo.lock for why the order matters).
    #    From here until commit, no other transfer can touch either wallet.
    locked = wallet_repo.lock(session, [from_wallet_id, to_wallet_id])
    source, destination = locked[from_wallet_id], locked[to_wallet_id]

    try:
        # 4. Checks run under the lock, on the current data, so nothing can change between
        #    "is there enough money?" and "take the money" (no check-then-act race).
        if source.status != "active" or destination.status != "active":
            raise wallets.WalletNotActiveError
        if source.currency != destination.currency:
            raise CurrencyMismatchError
        if wallet_repo.balance(session, source.id) < amount:
            raise InsufficientFundsError
        # The daily limit is checked under the same lock: two payments sent at once can't
        # both see "enough left today", because the second waits for the first to commit
        # and then counts it. Money moved between your own accounts isn't limited.
        if destination.user_id != source.user_id:
            limit = wallets.daily_limit(source)
            sent = wallets.sent_today(session, source)
            if sent + amount > limit:
                raise DailyLimitError(limit, max(limit - sent, 0))

        # 5. Write the transfer and its two ledger entries.
        movement = record_movement(
            session,
            kind="transfer",
            from_wallet_id=source.id,
            to_wallet_id=destination.id,
            amount=amount,
            note=note,
            at=at,
        )
        audit.record(
            session,
            "transfer.created",
            user_id,
            {
                "transfer_id": movement.id,
                "from_wallet_id": source.id,
                "to_wallet_id": destination.id,
                "amount": amount,
            },
        )
        if before_commit is not None:
            before_commit(movement)
    except Exception:
        session.rollback()  # releases the locks; nothing was written
        raise

    session.commit()  # saves everything and releases the locks
    if at is None:  # not the demo seed's backdated history
        metrics.money_moved("transfer", amount)

    # Only now that the money has really moved: tell the other person's open pages. Not
    # for your own accounts, and not for the demo seed's backdated history.
    if notify_recipient and at is None and destination.user_id not in (None, user_id):
        events.notify(
            destination.user_id,
            "money_received",
            amount=amount,
            name=people.names_for_users(session, [user_id]).get(user_id),
            wallet_id=destination.id,
            note=note,
        )

    # After the commit, in a transaction of its own: the money has moved either way, so a
    # bug or a slow query in the fraud rules must never undo or fail a payment.
    try:
        fraud.check_transfer(session, user_id, movement)
    except Exception:
        session.rollback()
        log.exception("fraud rules failed", extra={"transfer_id": movement.id})

    log.info(
        "transfer completed",
        extra={
            "transfer_id": movement.id,
            "from_wallet_id": movement.from_wallet_id,
            "to_wallet_id": movement.to_wallet_id,
            "amount": movement.amount,
        },
    )
    return movement
