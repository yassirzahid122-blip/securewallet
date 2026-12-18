"""Mobile check deposits, for customers. Admins review them in app/api/admin.py."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import Response

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.rate_limits import limit_check_deposits
from app.schemas.checks import CheckOut
from app.services import checks, wallets

router = APIRouter(prefix="/checks", tags=["checks"])


def read_photo(upload: UploadFile) -> bytes:
    """Read at most the size limit plus one byte, so a huge file is refused without
    being held in memory whole."""
    data = upload.file.read(checks.MAX_PHOTO_BYTES + 1)
    if len(data) > checks.MAX_PHOTO_BYTES:
        raise ApiError(
            status.HTTP_413_CONTENT_TOO_LARGE, "photo_too_large", "Each photo must be 5 MB or less"
        )
    return data


def check_not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "check_not_found", "Check not found")


def photo_response(data: bytes) -> Response:
    # Always served as JPEG: we re-saved every photo as one, whatever was uploaded.
    return Response(content=data, media_type="image/jpeg")


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_check_deposits)],
)
def deposit_check(
    user: CurrentUser,
    session: SessionDep,
    wallet_id: Annotated[int, Form()],
    amount: Annotated[int, Form(gt=0, le=checks.MAX_CHECK_AMOUNT, description="Centimes")],
    front: Annotated[UploadFile, File(description="Photo of the front, JPEG or PNG")],
    back: Annotated[UploadFile, File(description="Photo of the back, JPEG or PNG")],
) -> CheckOut:
    """Deposit a check with photos of both sides. It stays pending until the bank
    approves it; only then does the money reach the account."""
    front_data, back_data = read_photo(front), read_photo(back)
    try:
        check = checks.deposit(session, user.id, wallet_id, amount, front_data, back_data)
    except checks.BadPhotoError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "bad_photo",
            "Photos must be JPEG or PNG images of the check",
        ) from None
    except wallets.WalletNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found") from None
    except wallets.WalletNotActiveError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "wallet_not_active", "Wallet is not active"
        ) from None
    except checks.DuplicateCheckError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "duplicate_check", "This check was already deposited"
        ) from None
    return CheckOut.model_validate(check)


@router.get("")
def my_checks(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[CheckOut]:
    """Your check deposits, newest first."""
    return [CheckOut.model_validate(c) for c in checks.list_for_user(session, user.id, limit)]


@router.get("/{check_id}/{side}", response_class=Response)
def my_check_photo(
    check_id: int, side: checks.Side, user: CurrentUser, session: SessionDep
) -> Response:
    """A photo of one of your checks. Someone else's check answers 404, like a missing one."""
    try:
        return photo_response(checks.photo(session, check_id, side, user.id))
    except checks.CheckNotFoundError:
        raise check_not_found() from None
