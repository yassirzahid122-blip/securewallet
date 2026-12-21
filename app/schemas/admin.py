from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.wallets import Centimes


class AlertOut(BaseModel):
    id: int
    created_at: datetime
    rule: str
    user_id: int
    user_email: str
    wallet_id: int
    transfer_id: int
    details: dict[str, Any]
    reviewed_at: datetime | None
    reviewed_by: int | None
    resolution: str | None


class ReviewRequest(BaseModel):
    resolution: Literal["dismissed", "confirmed"]
    freeze_wallet: bool = False


class WalletStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None
    status: str


class DailyLimitRequest(BaseModel):
    # None goes back to the bank's default limit.
    daily_limit: Centimes | None


class DailyLimitOut(BaseModel):
    id: int
    daily_limit: int
    custom: bool = Field(description="False when the account uses the bank's default")


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    user_id: int | None
    action: str
    ip: str | None
    user_agent: str | None
    request_id: str | None
    details: dict[str, Any]
