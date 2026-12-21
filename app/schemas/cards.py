from datetime import date

from pydantic import BaseModel, ConfigDict

from app.schemas.text import Nickname
from app.schemas.wallets import Centimes


class CardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    wallet_id: int
    last4: str
    expires_on: date
    status: str
    payment_limit: int | None


class CardLimitRequest(BaseModel):
    payment_limit: Centimes | None  # null removes the limit


class CardPaymentRequest(BaseModel):
    merchant: Nickname  # the shop's name, shown in the history like a note
    amount: Centimes
