"""Virtual debit cards and simulated card payments.

A card payment moves money from the account to the system wallet, which stands for the
outside world (the shop's bank), exactly like a deposit in reverse. It's a ledger
movement of kind "card", so balances and the zero-sum rule hold as for any transfer.
"""

import calendar
import secrets
from collections.abc import Callable
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import metrics
from app.models import Card, Transfer, Wallet
from app.repositories import wallets as wallet_repo
from app.security import audit
from app.services import wallets
from app.services.ledger import record_movement
from app.services.transfers import InsufficientFundsError

CARD_YEARS = 3


class CardNotFoundError(Exception):
    pass


class CardExistsError(Exception):
    pass


class NotCheckingError(Exception):
    pass


class CardFrozenError(Exception):
    pass


class CardLimitError(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(limit)
        self.limit = limit


def _owned_card(session: Session, user_id: int, card_id: int) -> tuple[Card, Wallet]:
    card = session.get(Card, card_id)
    wallet = None if card is None else wallet_repo.get(session, card.wallet_id)
    if card is None or wallet is None or wallet.user_id != user_id:
        raise CardNotFoundError
    return card, wallet


def list_for_user(session: Session, user_id: int) -> list[Card]:
    return list(
        session.scalars(
            select(Card).join(Wallet, Wallet.id == Card.wallet_id).where(Wallet.user_id == user_id)
        ).all()
    )


def issue(session: Session, user_id: int, wallet_id: int) -> Card:
    wallet = wallets.get_owned(session, user_id, wallet_id)
    if wallet.account_type != "checking":
        raise NotCheckingError
    if session.scalar(select(Card.id).where(Card.wallet_id == wallet_id)) is not None:
        raise CardExistsError
    today = datetime.now(UTC).date()
    year = today.year + CARD_YEARS
    expires = date(year, today.month, calendar.monthrange(year, today.month)[1])
    # secrets, not random: even four digits shouldn't come from a guessable generator.
    card = Card(wallet_id=wallet_id, last4=f"{secrets.randbelow(10_000):04d}", expires_on=expires)
    session.add(card)
    session.flush()
    audit.record(session, "card.issued", user_id, {"card_id": card.id, "wallet_id": wallet_id})
    session.commit()  # the unique wallet_id stops a second card from a double click
    return card


def set_status(session: Session, user_id: int, card_id: int, status: str) -> Card:
    card, _ = _owned_card(session, user_id, card_id)
    if card.status != status:
        card.status = status
        action = "card.frozen" if status == "frozen" else "card.unfrozen"
        audit.record(session, action, user_id, {"card_id": card_id})
    session.commit()
    return card


def set_limit(session: Session, user_id: int, card_id: int, limit: int | None) -> Card:
    card, _ = _owned_card(session, user_id, card_id)
    card.payment_limit = limit
    audit.record(session, "card.limit_changed", user_id, {"card_id": card_id, "limit": limit})
    session.commit()
    return card


def pay(
    session: Session,
    user_id: int,
    card_id: int,
    merchant: str,
    amount: int,
    before_commit: Callable[[Transfer], None] | None = None,
) -> Transfer:
    """A simulated card payment at `merchant`."""
    card, wallet = _owned_card(session, user_id, card_id)
    system_wallet = wallet_repo.get_system_wallet(session, wallet.currency)
    # Lock the account like a transfer, then re-read the card under that lock: a freeze
    # or a new limit saved a moment ago is seen, and the balance can't change meanwhile.
    source = wallet_repo.lock(session, [wallet.id])[wallet.id]
    session.refresh(card)
    try:
        if card.status != "active":
            raise CardFrozenError
        if card.payment_limit is not None and amount > card.payment_limit:
            raise CardLimitError(card.payment_limit)
        if source.status != "active":
            raise wallets.WalletNotActiveError
        if wallet_repo.balance(session, source.id) < amount:
            raise InsufficientFundsError
        movement = record_movement(
            session,
            kind="card",
            from_wallet_id=source.id,
            to_wallet_id=system_wallet.id,
            amount=amount,
            note=merchant,
        )
        audit.record(
            session,
            "card.payment",
            user_id,
            {"card_id": card_id, "transfer_id": movement.id, "amount": amount},
        )
        if before_commit is not None:
            before_commit(movement)
    except Exception:
        session.rollback()
        raise
    session.commit()
    metrics.money_moved("card", amount)
    return movement
