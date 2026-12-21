"""SQLAlchemy table models.

Every model module is imported here, so that Alembic sees all tables through Base.metadata.
"""

from app.models.audit import AuditEntry
from app.models.card import Card
from app.models.check import Check
from app.models.fraud import FraudAlert
from app.models.idempotency import IdempotencyKey
from app.models.message import Message
from app.models.money_request import MoneyRequest
from app.models.payee import Payee
from app.models.schedule import ScheduledRun, ScheduledTransfer
from app.models.user import RefreshToken, User, UserDevice
from app.models.wallet import LedgerEntry, Transfer, Wallet

__all__ = [
    "AuditEntry",
    "Card",
    "Check",
    "FraudAlert",
    "IdempotencyKey",
    "LedgerEntry",
    "Message",
    "MoneyRequest",
    "Payee",
    "RefreshToken",
    "ScheduledRun",
    "ScheduledTransfer",
    "Transfer",
    "User",
    "UserDevice",
    "Wallet",
]
