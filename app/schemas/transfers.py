from typing import Self

from pydantic import BaseModel, model_validator

from app.schemas.text import Note
from app.schemas.wallets import Centimes


class TransferRequest(BaseModel):
    from_wallet_id: int
    to_wallet_id: int
    amount: Centimes
    note: Note | None = None

    @model_validator(mode="after")
    def different_wallets(self) -> Self:
        if self.from_wallet_id == self.to_wallet_id:
            raise ValueError("from_wallet_id and to_wallet_id must be different wallets")
        return self
