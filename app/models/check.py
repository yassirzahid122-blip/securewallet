"""Mobile check deposits.

A check is a promise to pay, not money: the bank holds it until it's checked. So a
deposited check stays "pending" and adds nothing to the balance. Only an admin's approval
writes the deposit to the ledger, in the same transaction that marks the check approved.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.db import Base


class Check(Base):
    __tablename__ = "checks"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status"),
        # Approved means credited: exactly the approved checks point to a ledger movement.
        CheckConstraint("(status = 'approved') = (transfer_id IS NOT NULL)", name="credited"),
        # A reviewed check says who reviewed it and when; a pending one says neither.
        CheckConstraint(
            "(status = 'pending') = (reviewed_at IS NULL)"
            " AND (reviewed_at IS NULL) = (reviewed_by IS NULL)",
            name="review_complete",
        ),
        # The same photo can't be deposited twice. A unique index decides it inside
        # PostgreSQL, so two uploads at the same moment can't both get through. A rejected
        # check frees its photo, so a customer can send it again.
        Index(
            "uq_checks_front_sha256_active",
            "front_sha256",
            unique=True,
            postgresql_where=text("status <> 'rejected'"),
        ),
        Index("ix_checks_user_id_id", "user_id", "id"),
        Index("ix_checks_pending", "id", postgresql_where=text("status = 'pending'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    amount: Mapped[int] = mapped_column(BigInteger)  # centimes, as everywhere
    status: Mapped[str] = mapped_column(String(10), server_default="pending")
    # The photos, re-saved as JPEG without their metadata (see app/services/checks.py).
    # deferred: lists of checks never load megabytes of images they don't show.
    front_image: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    back_image: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    front_sha256: Mapped[str] = mapped_column(String(64))
    rejection_reason: Mapped[str | None] = mapped_column(String(200))
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfers.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
