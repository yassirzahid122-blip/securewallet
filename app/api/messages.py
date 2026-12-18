"""Secure messages: a customer's conversation with the bank. Admins answer in admin.py."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, SessionDep
from app.api.rate_limits import limit_messages
from app.schemas.messages import MessageIn, MessageOut
from app.services import messages

router = APIRouter(prefix="/messages", tags=["messages"])


@router.get("")
def my_messages(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
) -> list[MessageOut]:
    """Your conversation with the bank, oldest first. Always your own: there is no id
    to change in the URL."""
    return [MessageOut.model_validate(m) for m in messages.conversation(session, user.id, limit)]


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_messages)])
def send_message(body: MessageIn, user: CurrentUser, session: SessionDep) -> MessageOut:
    """Write to the bank. An admin answers in the same conversation."""
    message = messages.write(session, user.id, user.id, body.body, from_bank=False)
    return MessageOut.model_validate(message)
