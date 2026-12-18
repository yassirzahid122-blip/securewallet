from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.text import Reason


class CheckOut(BaseModel):
    """A check deposit, without its photos (they have their own URLs)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    wallet_id: int
    amount: int
    status: str
    rejection_reason: str | None
    created_at: datetime
    reviewed_at: datetime | None


class AdminCheckOut(CheckOut):
    user_id: int
    user_email: str


class RejectCheckRequest(BaseModel):
    reason: Reason
