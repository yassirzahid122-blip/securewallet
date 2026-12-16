from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CurrentUser, SessionDep
from app.schemas.wallets import (
    DepositRequest,
    HistoryItemOut,
    TransferOut,
    WalletCreate,
    WalletOut,
)
from app.services import wallets
from app.services.wallets import WalletView

router = APIRouter(prefix="/wallets", tags=["wallets"])


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "Wallet not found")


def _out(view: WalletView) -> WalletOut:
    w = view.wallet
    return WalletOut(id=w.id, currency=w.currency, status=w.status, balance=view.balance)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_wallet(body: WalletCreate, user: CurrentUser, session: SessionDep) -> WalletOut:
    try:
        return _out(wallets.create(session, user.id, body.currency))
    except wallets.WalletAlreadyExistsError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"You already have a {body.currency} wallet"
        ) from None


@router.get("")
def list_wallets(user: CurrentUser, session: SessionDep) -> list[WalletOut]:
    return [_out(view) for view in wallets.list_for_user(session, user.id)]


@router.get("/{wallet_id}")
def get_wallet(wallet_id: int, user: CurrentUser, session: SessionDep) -> WalletOut:
    try:
        return _out(wallets.view(session, user.id, wallet_id))
    except wallets.WalletNotFoundError:
        raise _not_found() from None


@router.post("/{wallet_id}/deposits", status_code=status.HTTP_201_CREATED)
def deposit(
    wallet_id: int, body: DepositRequest, user: CurrentUser, session: SessionDep
) -> TransferOut:
    """Simulated deposit (no real bank): adds money to your wallet."""
    try:
        transfer = wallets.deposit(session, user.id, wallet_id, body.amount)
    except wallets.WalletNotFoundError:
        raise _not_found() from None
    except wallets.WalletNotActiveError:
        raise HTTPException(status.HTTP_409_CONFLICT, "Wallet is not active") from None
    return TransferOut.model_validate(transfer)


@router.get("/{wallet_id}/history")
def history(
    wallet_id: int,
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[HistoryItemOut]:
    """Ledger entries of the wallet, newest first."""
    try:
        items = wallets.history(session, user.id, wallet_id, limit, offset)
    except wallets.WalletNotFoundError:
        raise _not_found() from None
    return [HistoryItemOut.model_validate(item) for item in items]
