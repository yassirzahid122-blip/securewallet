"""What admins can do: review fraud alerts, freeze wallets, read the audit log."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app.models import AuditEntry, FraudAlert, User, Wallet
from app.repositories import users
from app.repositories import wallets as wallet_repo
from app.security import audit

AlertStatus = Literal["open", "reviewed", "all"]
Resolution = Literal["dismissed", "confirmed"]


class AlertNotFoundError(Exception):
    pass


class AlertAlreadyReviewedError(Exception):
    pass


class WalletNotFoundError(Exception):
    pass


class UserNotFoundError(Exception):
    pass


def list_alerts(
    session: Session, status: AlertStatus, limit: int, offset: int
) -> Sequence[Row[FraudAlert, str]]:
    query = select(FraudAlert, User.email).join(User, User.id == FraudAlert.user_id)
    if status == "open":
        query = query.where(FraudAlert.reviewed_at.is_(None))
    elif status == "reviewed":
        query = query.where(FraudAlert.reviewed_at.is_not(None))
    return session.execute(query.order_by(FraudAlert.id.desc()).limit(limit).offset(offset)).all()


def _set_wallet_status(session: Session, admin_id: int, wallet_id: int, status: str) -> Wallet:
    """Lock the wallet like a transfer does, then change its status.

    The lock waits for any transfer in progress on this wallet to finish. The next one
    checks the status under the same lock, so it sees "frozen": no transfer can slip
    through between the admin's decision and the change.
    """
    wallet = wallet_repo.lock(session, [wallet_id]).get(wallet_id)
    if wallet is None or wallet.kind != "user":
        raise WalletNotFoundError  # the system wallet is not the admins' to freeze
    if wallet.status != status:
        wallet.status = status
        action = "admin.wallet_frozen" if status == "frozen" else "admin.wallet_unfrozen"
        audit.record(session, action, admin_id, {"wallet_id": wallet_id})
    return wallet


def set_wallet_status(session: Session, admin_id: int, wallet_id: int, status: str) -> Wallet:
    try:
        wallet = _set_wallet_status(session, admin_id, wallet_id, status)
    except Exception:
        session.rollback()
        raise
    session.commit()
    return wallet


def set_daily_limit(session: Session, admin_id: int, wallet_id: int, limit: int | None) -> Wallet:
    """Give one account its own daily sending limit, or None for the bank's default.

    Locked like a transfer, so a payment in progress finishes under the old limit and the
    next one sees the new limit.
    """
    try:
        wallet = wallet_repo.lock(session, [wallet_id]).get(wallet_id)
        if wallet is None or wallet.kind != "user":
            raise WalletNotFoundError
        audit.record(
            session,
            "admin.daily_limit_changed",
            admin_id,
            {"wallet_id": wallet_id, "old": wallet.daily_limit, "new": limit},
        )
        wallet.daily_limit = limit
    except Exception:
        session.rollback()
        raise
    session.commit()
    return wallet


def review_alert(
    session: Session, admin_id: int, alert_id: int, resolution: Resolution, freeze_wallet: bool
) -> FraudAlert:
    """Close an alert, and freeze the wallet in the same transaction if asked."""
    try:
        # FOR UPDATE: two admins reviewing the same alert at once can't both close it.
        alert = session.get(FraudAlert, alert_id, with_for_update=True, populate_existing=True)
        if alert is None:
            raise AlertNotFoundError
        if alert.reviewed_at is not None:
            raise AlertAlreadyReviewedError
        alert.reviewed_at = datetime.now(UTC)
        alert.reviewed_by = admin_id
        alert.resolution = resolution
        audit.record(
            session,
            "admin.alert_reviewed",
            admin_id,
            {"alert_id": alert_id, "resolution": resolution, "freeze_wallet": freeze_wallet},
        )
        if freeze_wallet:
            _set_wallet_status(session, admin_id, alert.wallet_id, "frozen")
    except Exception:
        session.rollback()
        raise
    session.commit()
    return alert


def read_audit_log(
    session: Session, user_id: int | None, action: str | None, limit: int, offset: int
) -> Sequence[AuditEntry]:
    query = select(AuditEntry)
    if user_id is not None:
        query = query.where(AuditEntry.user_id == user_id)
    if action is not None:
        query = query.where(AuditEntry.action == action)
    return session.scalars(query.order_by(AuditEntry.id.desc()).limit(limit).offset(offset)).all()


def make_admin(session: Session, email: str) -> User:
    """Give a user the admin role. Used by the command line only, never by the API."""
    return _grant(session, email, "admin")


def make_support(session: Session, email: str) -> User:
    """Give a user the support role: they read and answer customers' messages, nothing else."""
    return _grant(session, email, "support")


def _grant(session: Session, email: str, role: str) -> User:
    user = users.get_by_email(session, email.lower())
    if user is None:
        raise UserNotFoundError
    if user.role != role:
        user.role = role
        audit.record(session, f"{role}.granted", user.id, {"by": "command line"})
    session.commit()
    return user
