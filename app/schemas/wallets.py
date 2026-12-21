from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.schemas.text import Nickname

# 1,000,000.00 MAD: a cap per operation, so a typo or an abuse cannot move absurd amounts.
MAX_AMOUNT = 100_000_000

# Whole centimes only. StrictInt refuses 10.5, "1000" and true instead of quietly
# converting them: a money API should never guess what the client meant.
Centimes = Annotated[StrictInt, Field(gt=0, le=MAX_AMOUNT, description="Amount in centimes")]

Currency = Literal["MAD"]


AccountType = Literal["checking", "savings"]


class WalletCreate(BaseModel):
    currency: Currency = "MAD"
    account_type: AccountType = "checking"
    nickname: Nickname | None = None


class WalletOut(BaseModel):
    id: int
    currency: str
    account_type: str
    nickname: str | None
    status: str
    created_at: datetime
    balance: int = Field(description="Balance in centimes, computed from the ledger")
    daily_limit: int = Field(description="Most it can send to other people in 24 hours")
    sent_today: int = Field(description="Sent to other people in the last 24 hours")
    goal_amount: int | None = Field(description="Savings goal in centimes, if one is set")
    goal_on: date | None = Field(description="The date the goal should be reached by")


class GoalRequest(BaseModel):
    amount: Centimes
    target_on: date | None = None


class DepositRequest(BaseModel):
    amount: Centimes


class TransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    from_wallet_id: int
    to_wallet_id: int
    amount: int
    note: str | None
    status: str
    created_at: datetime


class HistoryItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    entry_id: int
    transfer_id: int
    kind: str
    amount: int = Field(description="Signed centimes: negative when money left the wallet")
    counterparty_wallet_id: int | None
    note: str | None
    counterparty_name: str | None = Field(
        description='Short name of the other wallet\'s owner ("Sara B."), if they set one'
    )
    created_at: datetime


class RecipientOut(BaseModel):
    """Who a wallet belongs to, shown before sending money to it."""

    wallet_id: int
    currency: str
    name: str | None = Field(description='Short name ("Sara B."), or null if none is set')
