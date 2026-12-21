from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.text import Nickname


class PayeeIn(BaseModel):
    wallet_id: int = Field(gt=0, description="The other person's account number")
    nickname: Nickname


class PayeeRename(BaseModel):
    nickname: Nickname


class PayeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    wallet_id: int
    nickname: str
    name: str | None = Field(description="Short name of the account's owner, like Sara B.")
    created_at: datetime
