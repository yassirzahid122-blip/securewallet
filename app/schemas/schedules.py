from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.text import Note
from app.schemas.wallets import Centimes

Frequency = Literal["once", "weekly", "monthly"]


class ScheduleIn(BaseModel):
    from_wallet_id: int
    to_wallet_id: int
    amount: Centimes
    frequency: Frequency
    start_on: date = Field(description="First payment date (UTC), today or later")
    note: Note | None = None


class ScheduledRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_on: date
    status: str
    transfer_id: int | None
    error: str | None


class ScheduleOut(BaseModel):
    id: int
    from_wallet_id: int
    to_wallet_id: int
    amount: int
    note: str | None
    frequency: str
    status: str
    next_run_on: date | None = Field(description="None once it's completed or cancelled")
    created_at: datetime
    runs: list[ScheduledRunOut] = Field(description="The latest runs, newest first")
