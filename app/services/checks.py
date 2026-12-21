"""Mobile check deposits: a customer sends photos, an admin approves, the ledger credits.

Uploaded files are the riskiest input the API takes, so every photo is decoded and saved
again as a fresh JPEG before it's stored:
  - a file that only claims to be an image (a script, a PDF, an HTML page) fails to decode;
  - the EXIF metadata phones add, GPS location included, is left behind;
  - Pillow refuses "decompression bombs", small files that expand to gigapixels in memory.
"""

import hashlib
import io
import logging
import warnings
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal

from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from app import metrics
from app.models import Check
from app.repositories import wallets as wallet_repo
from app.security import audit
from app.services import events, wallets
from app.services.ledger import record_movement

log = logging.getLogger(__name__)

MAX_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB, plenty for a phone photo of a check
MAX_PHOTO_PIXELS = 40_000_000  # about 7,000 x 5,700: more than any phone camera
MAX_SIDE = 2_000  # stored photos are scaled down to this, enough to read a check
MAX_CHECK_AMOUNT = 5_000_000  # 50,000.00 MAD per check

Side = Literal["front", "back"]
CheckStatus = Literal["pending", "approved", "rejected"]


class BadPhotoError(Exception):
    """Not a JPEG or PNG we can read, or too big."""


class DuplicateCheckError(Exception):
    pass


class CheckNotFoundError(Exception):
    pass


class AlreadyReviewedError(Exception):
    pass


def clean_photo(data: bytes) -> bytes:
    """Return the photo as a new JPEG with no metadata, or raise BadPhotoError."""
    if len(data) > MAX_PHOTO_BYTES:
        raise BadPhotoError("too large")
    try:
        with warnings.catch_warnings():
            # Pillow only warns between the limit and twice the limit: make it an error.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format not in {"JPEG", "PNG"}:
                    raise BadPhotoError("not a JPEG or PNG")
                if image.width * image.height > MAX_PHOTO_PIXELS:
                    raise BadPhotoError("too many pixels")
                image.load()  # decodes every pixel: a broken or fake file fails here
                image.thumbnail((MAX_SIDE, MAX_SIDE))
                output = io.BytesIO()
                # Only the pixels are written: no EXIF, no GPS, no embedded anything.
                image.convert("RGB").save(output, format="JPEG", quality=85)
                return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        raise BadPhotoError("unreadable image") from error


def deposit(
    session: Session,
    user_id: int,
    wallet_id: int,
    amount: int,
    front: bytes,
    back: bytes,
    at: datetime | None = None,  # demo seed only, like ledger.record_movement
) -> Check:
    """Save a check for review. Nothing reaches the balance until an admin approves it."""
    wallet = wallets.get_owned(session, user_id, wallet_id)
    if wallet.status != "active":
        raise wallets.WalletNotActiveError
    check = Check(
        user_id=user_id,
        wallet_id=wallet.id,
        amount=amount,
        # The hash of the photo as sent, to spot the same check deposited twice.
        front_sha256=hashlib.sha256(front).hexdigest(),
        front_image=clean_photo(front),
        back_image=clean_photo(back),
    )
    if at is not None:
        check.created_at = at
    session.add(check)
    try:
        session.flush()
    except IntegrityError as error:
        session.rollback()
        raise DuplicateCheckError from error
    audit.record(
        session,
        "check.deposited",
        user_id,
        {"check_id": check.id, "wallet_id": wallet.id, "amount": amount},
    )
    session.commit()
    return check


def list_for_user(session: Session, user_id: int, limit: int = 20) -> Sequence[Check]:
    return session.scalars(
        select(Check).where(Check.user_id == user_id).order_by(Check.id.desc()).limit(limit)
    ).all()


def list_for_review(
    session: Session, status: CheckStatus, limit: int, offset: int
) -> Sequence[Check]:
    return session.scalars(
        select(Check).where(Check.status == status).order_by(Check.id).limit(limit).offset(offset)
    ).all()


def photo(session: Session, check_id: int, side: Side, user_id: int | None) -> bytes:
    """A photo of a check. With a user_id, only that user's own check (404 otherwise);
    admins call it with None."""
    column = Check.front_image if side == "front" else Check.back_image
    check = session.scalar(select(Check).options(undefer(column)).where(Check.id == check_id))
    if check is None or (user_id is not None and check.user_id != user_id):
        raise CheckNotFoundError
    return check.front_image if side == "front" else check.back_image


def approve(session: Session, admin_id: int, check_id: int) -> Check:
    """Credit the check's amount, exactly once.

    The check row is locked first. If two admins approve at the same moment, the second
    waits for the first to commit, then sees "approved" and is refused: the money is
    written once. Lock order is always check, then wallet, so this can't deadlock with
    another approval; transfers never lock checks at all.
    """
    check = session.get(Check, check_id, with_for_update=True, populate_existing=True)
    if check is None:
        session.rollback()
        raise CheckNotFoundError
    if check.status != "pending":
        session.rollback()
        raise AlreadyReviewedError
    system_wallet = wallet_repo.get_system_wallet(session, "MAD")
    wallet = wallet_repo.lock(session, [check.wallet_id])[check.wallet_id]
    if wallet.status != "active":
        session.rollback()
        raise wallets.WalletNotActiveError

    movement = record_movement(
        session,
        kind="deposit",
        from_wallet_id=system_wallet.id,
        to_wallet_id=wallet.id,
        amount=check.amount,
        note=f"Mobile check deposit #{check.id}",
    )
    check.status = "approved"
    check.transfer_id = movement.id
    check.reviewed_at = datetime.now(UTC)
    check.reviewed_by = admin_id
    audit.record(
        session,
        "check.approved",
        admin_id,
        {"check_id": check.id, "transfer_id": movement.id, "amount": check.amount},
    )
    session.commit()  # the deposit, its two ledger entries and the new status, together
    metrics.CHECKS_REVIEWED.labels("approved").inc()
    metrics.money_moved("deposit", check.amount)
    events.notify(
        check.user_id, "check_approved", amount=check.amount, check_id=check.id, wallet_id=wallet.id
    )
    return check


def reject(session: Session, admin_id: int, check_id: int, reason: str) -> Check:
    check = session.get(Check, check_id, with_for_update=True, populate_existing=True)
    if check is None:
        session.rollback()
        raise CheckNotFoundError
    if check.status != "pending":
        session.rollback()
        raise AlreadyReviewedError
    check.status = "rejected"
    check.rejection_reason = reason
    check.reviewed_at = datetime.now(UTC)
    check.reviewed_by = admin_id
    audit.record(session, "check.rejected", admin_id, {"check_id": check.id, "reason": reason})
    session.commit()
    metrics.CHECKS_REVIEWED.labels("rejected").inc()
    events.notify(check.user_id, "check_rejected", amount=check.amount, check_id=check.id)
    return check
