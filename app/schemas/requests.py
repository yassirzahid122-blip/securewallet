from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.text import Note
from app.schemas.wallets import Centimes


class RequestIn(BaseModel):
    to_wallet_id: int = Field(description="Your account the money should arrive in")
    payer_wallet_id: int = Field(description="An account number of the person you ask")
    amount: Centimes
    note: Note | None = None


class PayRequestIn(BaseModel):
    from_wallet_id: int = Field(description="Your account that pays")


class RequestOut(BaseModel):
    id: int
    direction: str = Field(description="'incoming' if you're asked to pay, else 'outgoing'")
    requester_name: str | None
    payer_name: str | None
    to_wallet_id: int
    amount: int
    note: str | None
    status: str
    transfer_id: int | None
    created_at: datetime
    resolved_at: datetime | None
