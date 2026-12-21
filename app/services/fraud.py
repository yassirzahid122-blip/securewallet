"""Fraud rules, run after each transfer. They raise alerts for an admin to review.

They flag rather than block: a rule is a guess, and refusing a real payment has a cost
too. An admin who confirms an alert can freeze the wallet (see the admin endpoints).
Every number they use comes from the database, the source of truth, and time is the
database's clock (now()), so the API's clock can't disagree with it.
"""

import logging
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app import metrics
from app.config import get_settings
from app.models import FraudAlert, Transfer, Wallet
from app.services import devices

log = logging.getLogger(__name__)


def _outgoing(wallet_id: int) -> Any:
    return select(func.count(Transfer.id)).where(
        Transfer.kind == "transfer", Transfer.from_wallet_id == wallet_id
    )


def _velocity(session: Session, transfer: Transfer) -> dict[str, Any] | None:
    """More than N transfers from one wallet in 60 seconds: a script, or a drained account."""
    limit = get_settings().fraud_velocity_limit
    recent = session.scalar(
        _outgoing(transfer.from_wallet_id).where(
            Transfer.created_at > func.now() - timedelta(seconds=60)
        )
    )
    if recent is None or recent <= limit:
        return None
    # One open alert per wallet per minute is enough: the 7th, 8th... transfer of the same
    # burst would only bury the admin in copies.
    already_open = session.scalar(
        select(
            exists().where(
                FraudAlert.wallet_id == transfer.from_wallet_id,
                FraudAlert.rule == "velocity",
                FraudAlert.reviewed_at.is_(None),
                FraudAlert.created_at > func.now() - timedelta(seconds=60),
            )
        )
    )
    if already_open:
        return None
    return {"transfers_last_minute": recent, "limit": limit}


def _unusual_amount(session: Session, transfer: Transfer) -> dict[str, Any] | None:
    """Far above what this wallet usually sends."""
    settings = get_settings()
    if transfer.amount < settings.fraud_unusual_min_amount:
        return None
    count, average = session.execute(
        select(func.count(Transfer.id), func.avg(Transfer.amount)).where(
            Transfer.kind == "transfer",
            Transfer.from_wallet_id == transfer.from_wallet_id,
            Transfer.id != transfer.id,
            Transfer.created_at > func.now() - timedelta(days=90),
        )
    ).one()
    if count < settings.fraud_min_history:
        return None  # too little history to know what "usual" is
    # avg() of integers comes back as an exact Decimal, never a float.
    if not isinstance(average, Decimal):  # count > 0, so avg is never NULL here
        raise TypeError(f"expected a Decimal average, got {average!r}")
    if transfer.amount <= settings.fraud_unusual_factor * average:
        return None
    return {"amount": transfer.amount, "average": int(average.to_integral_value())}


def _new_device_large(session: Session, user_id: int, transfer: Transfer) -> dict[str, Any] | None:
    """A large transfer from a device the account has only just started using: the
    typical pattern of a stolen password or session used from the thief's own device."""
    settings = get_settings()
    if transfer.amount < settings.fraud_large_amount:
        return None
    if not devices.is_new_device(session, user_id, settings.fraud_new_device_hours):
        return None
    return {"amount": transfer.amount, "device_hours": settings.fraud_new_device_hours}


def check_transfer(session: Session, user_id: int, transfer: Transfer) -> list[FraudAlert]:
    """Run every rule on a committed transfer and save the alerts they raise."""
    recipient = session.get(Wallet, transfer.to_wallet_id)
    if recipient is not None and recipient.user_id == user_id:
        # Money moved between the customer's own accounts never left them: a thief who
        # got in could only shuffle it around, so there's nothing for the rules to catch.
        return []
    results = {
        "velocity": _velocity(session, transfer),
        "unusual_amount": _unusual_amount(session, transfer),
        "new_device_large_transfer": _new_device_large(session, user_id, transfer),
    }
    alerts = [
        FraudAlert(
            user_id=user_id,
            wallet_id=transfer.from_wallet_id,
            transfer_id=transfer.id,
            rule=rule,
            details=details,
        )
        for rule, details in results.items()
        if details is not None
    ]
    session.add_all(alerts)
    session.commit()
    for alert in alerts:
        metrics.FRAUD_ALERTS.labels(alert.rule).inc()
    for alert in alerts:
        log.warning(
            "fraud alert",
            extra={"rule": alert.rule, "alert_id": alert.id, "transfer_id": transfer.id},
        )
    return alerts
