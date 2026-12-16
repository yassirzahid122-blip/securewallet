from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class FraudAlert(Base):
    """Raised by a fraud rule after a transfer; reviewed by an admin."""

    __tablename__ = "fraud_alerts"
    __table_args__ = (
        CheckConstraint(
            "rule IN ('velocity', 'unusual_amount', 'new_device_large_transfer')", name="rule"
        ),
        CheckConstraint("resolution IN ('dismissed', 'confirmed')", name="resolution"),
        # Reviewed alerts have who, when and the outcome; open ones have none of them.
        CheckConstraint(
            "(reviewed_at IS NULL) = (reviewed_by IS NULL)"
            " AND (reviewed_at IS NULL) = (resolution IS NULL)",
            name="review_complete",
        ),
        # The admin's list of open alerts reads this index.
        Index("ix_fraud_alerts_open", "id", postgresql_where=text("reviewed_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), index=True)
    transfer_id: Mapped[int] = mapped_column(ForeignKey("transfers.id"))
    rule: Mapped[str] = mapped_column(String(30))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolution: Mapped[str | None] = mapped_column(String(20))
