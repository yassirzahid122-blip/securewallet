"""Saved payees: the people a customer pays often, under a name they chose ("Mom")."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Payee(Base):
    __tablename__ = "payees"
    # One entry per account number per customer: saving Sara twice would only confuse.
    __table_args__ = (UniqueConstraint("user_id", "wallet_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Whose address book this is.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # The other person's account. Not a ledger row: a payee can be renamed or deleted.
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    nickname: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
