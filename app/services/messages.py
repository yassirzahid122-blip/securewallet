"""Secure messages with the bank."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Message, User
from app.security import audit
from app.services import events


class CustomerNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class Conversation:
    customer_id: int
    customer_email: str
    last_at: datetime
    last_from_bank: bool  # False: the customer wrote last, so the bank owes an answer
    count: int


def write(
    session: Session, customer_id: int, author_id: int, body: str, from_bank: bool
) -> Message:
    message = Message(customer_id=customer_id, author_id=author_id, from_bank=from_bank, body=body)
    session.add(message)
    session.flush()
    # The text itself stays out of the audit log: it can hold personal details.
    action = "message.answered" if from_bank else "message.sent"
    audit.record(session, action, author_id, {"message_id": message.id, "customer_id": customer_id})
    session.commit()
    return message


def answer(session: Session, admin_id: int, customer_id: int, body: str) -> Message:
    customer = session.get(User, customer_id)
    if customer is None or customer.is_staff:
        raise CustomerNotFoundError
    message = write(session, customer_id, admin_id, body, from_bank=True)
    events.notify(customer_id, "message_answered", message_id=message.id)
    return message


def conversation(session: Session, customer_id: int, limit: int = 100) -> list[Message]:
    """The newest messages of one customer's conversation, oldest first."""
    newest = session.scalars(
        select(Message)
        .where(Message.customer_id == customer_id)
        .order_by(Message.id.desc())
        .limit(limit)
    ).all()
    return list(reversed(newest))


def conversations(session: Session, limit: int = 50) -> Sequence[Conversation]:
    """Every customer who has written, those still waiting for an answer first."""
    last_id = (
        select(Message.customer_id, func.max(Message.id).label("last_id"), func.count().label("n"))
        .group_by(Message.customer_id)
        .subquery()
    )
    rows = session.execute(
        select(Message, User.email, last_id.c.n)
        .join(last_id, Message.id == last_id.c.last_id)
        .join(User, User.id == Message.customer_id)
        .order_by(Message.from_bank, Message.id.desc())
        .limit(limit)
    ).all()
    return [
        Conversation(
            customer_id=m.customer_id,
            customer_email=email,
            last_at=m.created_at,
            last_from_bank=m.from_bank,
            count=n,
        )
        for m, email, n in rows
    ]
