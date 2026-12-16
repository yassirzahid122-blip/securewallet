from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

UNIQUE_KEY_CONSTRAINT = "uq_idempotency_keys_user_id_key"


class IdempotencyKey(Base):
    """The saved result of a money request, so a retry returns it instead of paying twice."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        # Keys belong to a user: two users can pick the same key without clashing. This
        # unique index is also what stops two identical requests at the same moment.
        UniqueConstraint("user_id", "key", name=UNIQUE_KEY_CONSTRAINT),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    key: Mapped[str] = mapped_column(String(255))
    # SHA-256 of method, path and body: tells "a retry" apart from "a different request".
    request_hash: Mapped[str] = mapped_column(String(64))
    response_status: Mapped[int]
    response_body: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
