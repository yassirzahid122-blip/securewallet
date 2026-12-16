from fastapi import APIRouter, HTTPException, status

from app.api.deps import CurrentUser, SessionDep
from app.schemas.transfers import TransferRequest
from app.schemas.wallets import TransferOut
from app.services import transfers, wallets

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_transfer(body: TransferRequest, user: CurrentUser, session: SessionDep) -> TransferOut:
    """Send money from one of your wallets to another user's wallet."""
    try:
        movement = transfers.transfer(
            session, user.id, body.from_wallet_id, body.to_wallet_id, body.amount
        )
    except transfers.SameWalletError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Cannot transfer to the same wallet"
        ) from None
    except wallets.WalletNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wallet not found") from None
    except transfers.RecipientNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recipient wallet not found") from None
    except wallets.WalletNotActiveError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Wallet is not active") from None
    except transfers.CurrencyMismatchError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Wallets use different currencies"
        ) from None
    except transfers.InsufficientFundsError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Insufficient funds") from None
    return TransferOut.model_validate(movement)
