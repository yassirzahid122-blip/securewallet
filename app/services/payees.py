"""Saved payees. Each customer sees and changes only their own (404 for anyone else's)."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Payee, User
from app.repositories import wallets as wallet_repo
from app.security import audit
from app.services import people

# Plenty for an address book; a cap so a script can't fill the table.
MAX_PAYEES = 50


class PayeeNotFoundError(Exception):
    pass


class PayeeAccountError(Exception):
    """The account number doesn't exist, or it's one of the customer's own accounts."""


class DuplicatePayeeError(Exception):
    pass


class PayeeLimitError(Exception):
    pass


@dataclass(frozen=True)
class PayeeView:
    id: int
    wallet_id: int
    nickname: str
    name: str | None  # the short name of the account's owner ("Sara B."), as on a review
    created_at: datetime


def _views(session: Session, payees: list[Payee]) -> list[PayeeView]:
    names = people.names_for_wallets(session, (p.wallet_id for p in payees))
    return [
        PayeeView(p.id, p.wallet_id, p.nickname, names.get(p.wallet_id), p.created_at)
        for p in payees
    ]


def _owned(session: Session, user_id: int, payee_id: int) -> Payee:
    payee = session.get(Payee, payee_id)
    if payee is None or payee.user_id != user_id:
        raise PayeeNotFoundError
    return payee


def list_for_user(session: Session, user_id: int) -> list[PayeeView]:
    payees = session.scalars(
        select(Payee).where(Payee.user_id == user_id).order_by(Payee.nickname, Payee.id)
    ).all()
    return _views(session, list(payees))


def add(session: Session, user_id: int, wallet_id: int, nickname: str) -> PayeeView:
    wallet = wallet_repo.get(session, wallet_id)
    if wallet is None or wallet.kind != "user" or wallet.user_id == user_id:
        raise PayeeAccountError
    # Locked like opening an account: two quick "add" clicks can't both pass the count.
    session.get(User, user_id, with_for_update=True)
    existing = session.scalars(select(Payee).where(Payee.user_id == user_id)).all()
    if any(p.wallet_id == wallet_id for p in existing):
        session.rollback()
        raise DuplicatePayeeError
    if len(existing) >= MAX_PAYEES:
        session.rollback()
        raise PayeeLimitError
    payee = Payee(user_id=user_id, wallet_id=wallet_id, nickname=nickname)
    session.add(payee)
    session.flush()
    # Adding a payee is a classic first step of account takeover fraud, so it's audited.
    audit.record(session, "payee.added", user_id, {"payee_id": payee.id, "wallet_id": wallet_id})
    session.commit()
    return _views(session, [payee])[0]


def rename(session: Session, user_id: int, payee_id: int, nickname: str) -> PayeeView:
    payee = _owned(session, user_id, payee_id)
    payee.nickname = nickname
    session.commit()
    return _views(session, [payee])[0]


def remove(session: Session, user_id: int, payee_id: int) -> None:
    payee = _owned(session, user_id, payee_id)
    session.delete(payee)
    audit.record(session, "payee.removed", user_id, {"payee_id": payee_id})
    session.commit()
