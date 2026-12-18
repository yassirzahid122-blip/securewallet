from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Header, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.idempotency import IdempotencyKeyHeader, run_idempotent
from app.api.rate_limits import limit_transfers
from app.config import get_settings
from app.models import Transfer
from app.schemas.transfers import TransferRequest
from app.schemas.wallets import TransferOut
from app.services import idempotency, transfers, two_factor, wallets

router = APIRouter(prefix="/transfers", tags=["transfers"])

TotpCodeHeader = Annotated[
    str | None,
    Header(
        alias="X-TOTP-Code",
        pattern=r"^[0-9]{6}$",
        description="A current 2FA code. Required for large transfers.",
    ),
]


def _mad(centimes: int) -> str:
    # Integer arithmetic for display too: no float ever touches an amount.
    return f"{centimes // 100:,}.{centimes % 100:02d} MAD"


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
    totp_code: TotpCodeHeader = None,
) -> JSONResponse:
    """Send money from one of your wallets to another user's wallet.

    Retrying with the same `Idempotency-Key` returns the first response and moves no money.
    Large transfers (5,000.00 MAD or more by default) need 2FA on and an `X-TOTP-Code`.
    """
    threshold = get_settings().large_transfer_amount
    large = body.amount >= threshold
    if large and not user.two_factor_enabled:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "two_factor_setup_required",
            f"Transfers of {_mad(threshold)} or more need two-factor login turned on",
        )
    if large and totp_code is None:
        raise ApiError(
            status.HTTP_403_FORBIDDEN,
            "two_factor_code_required",
            f"Transfers of {_mad(threshold)} or more need an X-TOTP-Code header",
        )

    def perform(save_key: Callable[[Transfer], None]) -> Transfer:
        # The code is checked here, only when a new transfer is really made: a retry that
        # replays a saved answer moves no money, so it needs no fresh code.
        if large and totp_code is not None:
            two_factor.check_code(session, user.id, totp_code)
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
    except two_factor.InvalidCodeError:
        raise ApiError(
            status.HTTP_403_FORBIDDEN, "invalid_two_factor_code", "Invalid or already used code"
        ) from None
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
