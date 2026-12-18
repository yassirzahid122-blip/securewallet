"""Secure messages between a customer and the bank.

Each customer has one conversation with the bank. A message is written either by the
customer or by an admin answering for the bank; messages are never edited afterwards.
"""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_customer_id_id", "customer_id", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Whose conversation this is: always the customer, even for the bank's replies.
    customer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Who wrote it: the customer, or the admin who answered.
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    from_bank: Mapped[bool] = mapped_column(Boolean)
    body: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
