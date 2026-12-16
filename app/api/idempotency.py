from collections.abc import Callable
from typing import Annotated

from fastapi import Header, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import ApiError
from app.models import Transfer
from app.schemas.wallets import TransferOut
from app.services import idempotency
from app.services.idempotency import SavedResponse

IdempotencyKeyHeader = Annotated[
    str,
    Header(
        min_length=1,
        max_length=255,
        pattern=r"^[A-Za-z0-9_.:\-]+$",
        description="A unique value per payment (a UUID is best). Send the same value again "
        "when you retry: the payment is made at most once.",
    ),
]

BeforeCommit = Callable[[Transfer], None]


def run_idempotent(
    session: Session,
    user_id: int,
    key: str,
    request_hash: str,
    perform: Callable[[BeforeCommit], Transfer],
) -> JSONResponse:
    """Run a money operation at most once per (user, key) and return its response.

    `perform` does the operation and must call the given function inside its transaction,
    just before committing, so the key and the transfer are saved together or not at all.
    """
    saved = _lookup(session, user_id, key, request_hash)
    if saved is not None:
        return _replay(saved)

    def save_key(transfer: Transfer) -> None:
        body = TransferOut.model_validate(transfer).model_dump(mode="json")
        idempotency.save(session, user_id, key, request_hash, status.HTTP_201_CREATED, body)

    try:
        transfer = perform(save_key)
    except IntegrityError as error:
        # Two requests with the same key ran at the same moment and both got past the
        # lookup. The unique index let only one commit; this one was rolled back whole,
        # transfer included, so no money moved twice. Answer with the winner's response.
        session.rollback()
        if not idempotency.is_duplicate_key(error):
            raise
        saved = _lookup(session, user_id, key, request_hash)
        if saved is None:  # pragma: no cover - the winner's row is committed by now
            raise
        return _replay(saved)

    return JSONResponse(
        TransferOut.model_validate(transfer).model_dump(mode="json"),
        status_code=status.HTTP_201_CREATED,
    )


def _lookup(session: Session, user_id: int, key: str, request_hash: str) -> SavedResponse | None:
    try:
        return idempotency.lookup(session, user_id, key, request_hash)
    except idempotency.IdempotencyKeyMismatchError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "idempotency_key_reused",
            "This Idempotency-Key was already used for a different request",
        ) from None


def _replay(saved: SavedResponse) -> JSONResponse:
    return JSONResponse(
        saved.body, status_code=saved.status_code, headers={"Idempotent-Replayed": "true"}
    )
