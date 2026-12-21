"""Money requests between customers.

Only the person asked can pay or decline a request, and only the requester can cancel
it; anyone else gets 404. Paying moves the money through transfers.transfer, so the
balance check, the daily limit and frozen accounts apply as for any payment.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import MoneyRequest, Transfer, User
from app.repositories import wallets as wallet_repo
from app.security import audit
from app.services import events, people, transfers, wallets

# Pending requests one customer may have out at once, so nobody can flood others with them.
MAX_PENDING = 20


class RequestNotFoundError(Exception):
    pass


class RequestNotPendingError(Exception):
    pass


class RequestPayerError(Exception):
    """No other customer has this account number."""


class RequestLimitError(Exception):
    pass


@dataclass(frozen=True)
class RequestView:
    request: MoneyRequest
    requester_name: str | None
    payer_name: str | None


def _views(session: Session, requests: list[MoneyRequest]) -> list[RequestView]:
    ids = {r.requester_id for r in requests} | {r.payer_id for r in requests}
    names = people.names_for_users(session, ids)
    return [RequestView(r, names.get(r.requester_id), names.get(r.payer_id)) for r in requests]


def create(
    session: Session,
    requester_id: int,
    to_wallet_id: int,
    payer_wallet_id: int,
    amount: int,
    note: str | None = None,
) -> RequestView:
    """Ask the owner of `payer_wallet_id` to pay `amount` into `to_wallet_id`."""
    wallets.get_owned(session, requester_id, to_wallet_id)
    payer_wallet = wallet_repo.get(session, payer_wallet_id)
    if (
        payer_wallet is None
        or payer_wallet.kind != "user"
        or payer_wallet.user_id is None
        or payer_wallet.user_id == requester_id
    ):
        raise RequestPayerError
    session.get(User, requester_id, with_for_update=True)  # one count at a time
    pending = session.scalars(
        select(MoneyRequest.id).where(
            MoneyRequest.requester_id == requester_id, MoneyRequest.status == "pending"
        )
    ).all()
    if len(pending) >= MAX_PENDING:
        session.rollback()
        raise RequestLimitError
    request = MoneyRequest(
        requester_id=requester_id,
        to_wallet_id=to_wallet_id,
        payer_id=payer_wallet.user_id,
        amount=amount,
        note=note,
        status="pending",
    )
    session.add(request)
    session.flush()
    audit.record(
        session, "request.created", requester_id, {"request_id": request.id, "amount": amount}
    )
    session.commit()
    view = _views(session, [request])[0]
    events.notify(
        request.payer_id, "request_received", amount=amount, name=view.requester_name, note=note
    )
    return view


def list_for_user(session: Session, user_id: int, limit: int = 50) -> list[RequestView]:
    requests = session.scalars(
        select(MoneyRequest)
        .where(or_(MoneyRequest.requester_id == user_id, MoneyRequest.payer_id == user_id))
        .order_by(MoneyRequest.id.desc())
        .limit(limit)
    ).all()
    return _views(session, list(requests))


def _lock(session: Session, request_id: int, user_id: int, role: str) -> MoneyRequest:
    """Lock the request row; 404 unless this user is its payer (or requester)."""
    request = session.get(MoneyRequest, request_id, with_for_update=True, populate_existing=True)
    owner = None if request is None else getattr(request, f"{role}_id")
    if request is None or owner != user_id:
        session.rollback()
        raise RequestNotFoundError
    if request.status != "pending":
        session.rollback()
        raise RequestNotPendingError
    return request


def pay(session: Session, payer_id: int, request_id: int, from_wallet_id: int) -> RequestView:
    # The request row is locked first, then the wallets (inside transfers.transfer). A
    # second "pay" waits on the request lock, then finds it paid: it can't pay twice.
    request = _lock(session, request_id, payer_id, "payer")

    def settle(movement: Transfer) -> None:
        request.status = "paid"
        request.transfer_id = movement.id
        request.resolved_at = datetime.now(UTC)
        audit.record(
            session,
            "request.paid",
            payer_id,
            {"request_id": request_id, "transfer_id": movement.id},
        )

    transfers.transfer(
        session,
        payer_id,
        from_wallet_id,
        request.to_wallet_id,
        request.amount,
        before_commit=settle,
        note=request.note,
        notify_recipient=False,  # "request paid" below says it better than "money received"
    )
    view = _views(session, [request])[0]
    events.notify(
        request.requester_id,
        "request_paid",
        amount=request.amount,
        name=view.payer_name,
        wallet_id=request.to_wallet_id,
    )
    return view


def _close(session: Session, user_id: int, request_id: int, role: str, status: str) -> RequestView:
    request = _lock(session, request_id, user_id, role)
    request.status = status
    request.resolved_at = datetime.now(UTC)
    audit.record(session, f"request.{status}", user_id, {"request_id": request_id})
    session.commit()
    return _views(session, [request])[0]


def decline(session: Session, payer_id: int, request_id: int) -> RequestView:
    return _close(session, payer_id, request_id, "payer", "declined")


def cancel(session: Session, requester_id: int, request_id: int) -> RequestView:
    return _close(session, requester_id, request_id, "requester", "cancelled")
