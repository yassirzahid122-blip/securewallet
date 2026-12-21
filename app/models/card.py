"""Virtual debit cards, one per checking account.

Only the last four digits and the expiry are stored and shown: no full card number and
no security code exist anywhere in the app, so there is nothing card-shaped to leak.
"""

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, Date, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Card(Base):
    __tablename__ = "cards"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'frozen')", name="status"),
        CheckConstraint("payment_limit > 0", name="payment_limit_positive"),
        CheckConstraint("last4 ~ '^[0-9]{4}$'", name="last4_digits"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), unique=True)
    last4: Mapped[str] = mapped_column(String(4))
    expires_on: Mapped[date] = mapped_column(Date)
    # Frozen by the customer (a lost card, say): card payments stop, transfers don't.
    status: Mapped[str] = mapped_column(String(10), server_default="active")
    # Most one card payment may be, in centimes. NULL: no limit beyond the balance.
    payment_limit: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
