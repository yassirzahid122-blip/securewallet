"""Scheduled and recurring transfers.

A `ScheduledTransfer` is the plan ("2,000 MAD to savings on the 1st of every month"). The
worker pays it when it's due, and writes one `ScheduledRun` per date it handled.

The unique (schedule_id, run_on) constraint is what makes a run pay at most once: the
run row is saved in the same transaction as the transfer, so if two workers, or a retry
after a crash, try the same date, the second can't save its run row and its transfer is
rolled back with it.
"""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ScheduledTransfer(Base):
    __tablename__ = "scheduled_transfers"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("from_wallet_id <> to_wallet_id", name="different_wallets"),
        CheckConstraint("frequency IN ('once', 'weekly', 'monthly')", name="frequency"),
        CheckConstraint("status IN ('active', 'completed', 'cancelled')", name="status"),
        CheckConstraint("day_of_month BETWEEN 1 AND 31", name="day_of_month"),
        # What the worker asks for on every pass: the active schedules that are due.
        Index("ix_scheduled_transfers_due", "status", "next_run_on"),
        Index("ix_scheduled_transfers_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    from_wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    to_wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    amount: Mapped[int] = mapped_column(BigInteger)  # centimes
    note: Mapped[str | None] = mapped_column(String(140))
    frequency: Mapped[str] = mapped_column(String(10))
    # The day a monthly schedule aims for. Kept apart from next_run_on: a schedule on the
    # 31st pays on 28 February, and must go back to the 31st in March, not stay on the 28th.
    day_of_month: Mapped[int] = mapped_column(SmallInteger)
    next_run_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ScheduledRun(Base):
    __tablename__ = "scheduled_runs"
    __table_args__ = (
        UniqueConstraint("schedule_id", "run_on"),
        CheckConstraint("status IN ('paid', 'failed')", name="status"),
        CheckConstraint("(status = 'paid') = (transfer_id IS NOT NULL)", name="paid_has_transfer"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    schedule_id: Mapped[int] = mapped_column(ForeignKey("scheduled_transfers.id"))
    run_on: Mapped[date] = mapped_column(Date)  # the date it was due, not when it ran
    status: Mapped[str] = mapped_column(String(10))
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfers.id"))
    # Why it failed, as an error code the app can explain ("insufficient_funds").
    error: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
