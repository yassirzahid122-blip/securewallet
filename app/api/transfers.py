from collections.abc import Callable

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.idempotency import IdempotencyKeyHeader, run_idempotent
from app.api.rate_limits import limit_transfers
from app.models import Transfer
from app.schemas.transfers import TransferRequest
from app.schemas.wallets import TransferOut
from app.services import idempotency, transfers, wallets

router = APIRouter(prefix="/transfers", tags=["transfers"])


def _mad(centimes: int) -> str:
    # Integer arithmetic for display too: no float ever touches an amount.
    return f"{centimes // 100:,}.{centimes % 100:02d} MAD"


# What a payment can run into, from POST /transfers or from paying a money request.
TRANSFER_ERRORS = (
    transfers.DailyLimitError,
    transfers.SameWalletError,
    transfers.RecipientNotFoundError,
    transfers.CurrencyMismatchError,
    transfers.InsufficientFundsError,
    wallets.WalletNotFoundError,
    wallets.WalletNotActiveError,
)


def transfer_error(error: Exception) -> ApiError:
    """The API error for one of TRANSFER_ERRORS."""
    if isinstance(error, transfers.DailyLimitError):
        return ApiError(
            status.HTTP_409_CONFLICT,
            "daily_limit_exceeded",
            f"This account can send {_mad(error.remaining)} more to other people today "
            f"(its limit is {_mad(error.limit)} in 24 hours)",
        )
    if isinstance(error, transfers.SameWalletError):
        return ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "same_wallet",
            "Cannot transfer to the same wallet",
        )
    if isinstance(error, wallets.WalletNotFoundError):
        return ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found")
    if isinstance(error, transfers.RecipientNotFoundError):
        return ApiError(
            status.HTTP_404_NOT_FOUND, "recipient_not_found", "Recipient wallet not found"
        )
    if isinstance(error, wallets.WalletNotActiveError):
        return ApiError(status.HTTP_409_CONFLICT, "wallet_not_active", "Wallet is not active")
    if isinstance(error, transfers.CurrencyMismatchError):
        return ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "currency_mismatch",
            "Wallets use different currencies",
        )
    return ApiError(status.HTTP_409_CONFLICT, "insufficient_funds", "Insufficient funds")


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=TransferOut,
    dependencies=[Depends(limit_transfers)],
)
def create_transfer(
    body: TransferRequest,
    user: CurrentUser,
    session: SessionDep,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    """Send money from one of your wallets to another user's wallet.

    Retrying with the same `Idempotency-Key` returns the first response and moves no money.
    """

    def perform(save_key: Callable[[Transfer], None]) -> Transfer:
        return transfers.transfer(
            session,
            user.id,
            body.from_wallet_id,
            body.to_wallet_id,
            body.amount,
            before_commit=save_key,
            note=body.note,
        )

    request_hash = idempotency.fingerprint("POST", "/transfers", body.model_dump(mode="json"))
    try:
        return run_idempotent(session, user.id, idempotency_key, request_hash, perform)
    except TRANSFER_ERRORS as error:
        raise transfer_error(error) from None
