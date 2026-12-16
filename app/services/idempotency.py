"""Idempotency keys: a retried money request must never move money twice.

A client picks a unique key (a UUID) for each payment and sends it again on every retry.
The first request that succeeds saves its response under that key, in the same database
transaction as the transfer itself. Later requests with the key get that saved response
back and move no money.
"""

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import IdempotencyKey
from app.models.idempotency import UNIQUE_KEY_CONSTRAINT


class IdempotencyKeyMismatchError(Exception):
    """The key was already used for a different request."""


@dataclass(frozen=True)
class SavedResponse:
    status_code: int
    body: dict[str, Any]


def fingerprint(method: str, path: str, payload: dict[str, Any]) -> str:
    """A stable hash of the request: same request -> same hash, whatever the key order."""
    canonical = json.dumps(
        {"method": method, "path": path, "body": payload}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def lookup(session: Session, user_id: int, key: str, request_hash: str) -> SavedResponse | None:
    saved = session.scalar(
        select(IdempotencyKey).where(IdempotencyKey.user_id == user_id, IdempotencyKey.key == key)
    )
    if saved is None:
        return None
    if saved.request_hash != request_hash:
        # Same key, different request: almost certainly a client bug. Refuse rather than
        # guess, and never replay a response that belongs to another request.
        raise IdempotencyKeyMismatchError
    return SavedResponse(saved.response_status, saved.response_body)


def save(
    session: Session,
    user_id: int,
    key: str,
    request_hash: str,
    status_code: int,
    body: dict[str, Any],
) -> None:
    """Add the key to the session. The caller commits it together with the transfer."""
    session.add(
        IdempotencyKey(
            user_id=user_id,
            key=key,
            request_hash=request_hash,
            response_status=status_code,
            response_body=body,
        )
    )


def is_duplicate_key(error: IntegrityError) -> bool:
    """True if the commit failed because another request saved this key first."""
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == UNIQUE_KEY_CONSTRAINT
