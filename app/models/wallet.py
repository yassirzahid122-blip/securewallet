"""Wallets, transfers and the double-entry ledger.

Every money movement is one row in `transfers` plus exactly two rows in `ledger_entries`:
minus the amount on the wallet the money leaves, plus the amount on the wallet it reaches.
The two always sum to 0, so money is never created or lost, only moved. A wallet's
balance is the sum of its ledger entries.

Deposits come from the system wallet, which stands for the outside world (the bank). Its
balance goes negative by exactly the total deposited, so the whole ledger always sums to 0.
"""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Wallet(Base):
    __tablename__ = "wallets"
    __table_args__ = (
        CheckConstraint("kind IN ('user', 'system')", name="kind"),
        CheckConstraint("account_type IN ('checking', 'savings')", name="account_type"),
        Index("ix_wallets_user_id", "user_id"),
        CheckConstraint("status IN ('active', 'frozen')", name="status"),
        CheckConstraint("daily_limit > 0", name="daily_limit_positive"),
        CheckConstraint("goal_amount > 0", name="goal_amount_positive"),
        # A target date only makes sense with a target amount.
        CheckConstraint(
            "goal_on IS NULL OR goal_amount IS NOT NULL", name="goal_date_needs_amount"
        ),
        # A user wallet has an owner; the system wallet has none.
        CheckConstraint("(kind = 'system') = (user_id IS NULL)", name="owner_matches_kind"),
        # Only one system wallet per currency.
        Index(
            "uq_wallets_system_currency",
            "currency",
            unique=True,
            postgresql_where=text("kind = 'system'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(10), server_default="user")
    currency: Mapped[str] = mapped_column(String(3))
    # A user can hold several accounts (see MAX_ACCOUNTS in app/services/wallets.py).
    # Both types follow the same ledger rules; the type is what the customer chose it for.
    account_type: Mapped[str] = mapped_column(String(10), server_default="checking")
    nickname: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10), server_default="active")
    # Most this account may send to other people in 24 hours, in centimes. NULL means the
    # bank's default (settings.daily_send_limit); only an admin sets another value.
    daily_limit: Mapped[int | None] = mapped_column(BigInteger)
    # A savings goal: what the customer wants to reach, and optionally by when. Progress
    # is the balance from the ledger, so there is no second number to keep in step.
    goal_amount: Mapped[int | None] = mapped_column(BigInteger)
    goal_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("from_wallet_id <> to_wallet_id", name="different_wallets"),
        CheckConstraint("kind IN ('deposit', 'transfer', 'card')", name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    from_wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), index=True)
    to_wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), index=True)
    # Whole centimes (1 MAD = 100). Never a float: 0.1 + 0.2 != 0.3 in floating point.
    amount: Mapped[int] = mapped_column(BigInteger)
    # What the payment is for ("Rent", "Dinner"), written by the sender. Both sides see it.
    note: Mapped[str | None] = mapped_column(String(140))
    status: Mapped[str] = mapped_column(String(10), server_default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LedgerEntry(Base):
    """Insert-only: a database trigger rejects any UPDATE or DELETE (see migration 0002)."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("amount <> 0", name="amount_not_zero"),
        # Serves both the balance sum and the newest-first history of one wallet.
        Index("ix_ledger_entries_wallet_id_id", "wallet_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfers.id"), index=True)
    # Signed centimes: negative when money leaves the wallet, positive when it arrives.
    amount: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
