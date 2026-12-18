from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.text import MessageText


class MessageIn(BaseModel):
    body: MessageText


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_bank: bool
    body: str
    created_at: datetime


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    customer_id: int
    customer_email: str
    last_at: datetime
    last_from_bank: bool
    count: int
