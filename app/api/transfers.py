from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.idempotency import IdempotencyKeyHeader, run_idempotent
from app.schemas.transfers import TransferRequest
from app.schemas.wallets import TransferOut
from app.services import idempotency, transfers, wallets

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post("", status_code=status.HTTP_201_CREATED, response_model=TransferOut)
def create_transfer(
    body: TransferRequest,
    user: CurrentUser,
    session: SessionDep,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    """Send money from one of your wallets to another user's wallet.

    Retrying with the same `Idempotency-Key` returns the first response and moves no money.
    """
    request_hash = idempotency.fingerprint("POST", "/transfers", body.model_dump(mode="json"))
    try:
        return run_idempotent(
            session,
            user.id,
            idempotency_key,
            request_hash,
            lambda save_key: transfers.transfer(
                session,
                user.id,
                body.from_wallet_id,
                body.to_wallet_id,
                body.amount,
                before_commit=save_key,
            ),
        )
    except transfers.SameWalletError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "same_wallet",
            "Cannot transfer to the same wallet",
        ) from None
    except wallets.WalletNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found") from None
    except transfers.RecipientNotFoundError:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "recipient_not_found", "Recipient wallet not found"
        ) from None
    except wallets.WalletNotActiveError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "wallet_not_active", "Wallet is not active"
        ) from None
    except transfers.CurrencyMismatchError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "currency_mismatch",
            "Wallets use different currencies",
        ) from None
    except transfers.InsufficientFundsError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "insufficient_funds", "Insufficient funds"
        ) from None
