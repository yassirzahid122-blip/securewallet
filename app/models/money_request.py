"""Money requests: one customer asks another to pay them an amount."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MoneyRequest(Base):
    __tablename__ = "money_requests"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("requester_id <> payer_id", name="not_yourself"),
        CheckConstraint("status IN ('pending', 'paid', 'declined', 'cancelled')", name="status"),
        # A paid request points at exactly the transfer that paid it, and only then.
        CheckConstraint("(status = 'paid') = (transfer_id IS NOT NULL)", name="paid_has_transfer"),
        Index("ix_money_requests_payer_id", "payer_id"),
        Index("ix_money_requests_requester_id", "requester_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # The requester's account the money goes to.
    to_wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    # Who is asked to pay. They choose which of their accounts pays when they accept.
    payer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    amount: Mapped[int] = mapped_column(BigInteger)  # centimes
    note: Mapped[str | None] = mapped_column(String(140))
    status: Mapped[str] = mapped_column(String(10), server_default="pending")
    # unique: one transfer can never settle two requests.
    transfer_id: Mapped[int | None] = mapped_column(ForeignKey("transfers.id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
