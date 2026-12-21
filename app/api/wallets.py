from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse, Response

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.idempotency import IdempotencyKeyHeader, run_idempotent
from app.api.rate_limits import limit_recipient_lookups
from app.schemas.wallets import (
    DepositRequest,
    GoalRequest,
    HistoryItemOut,
    RecipientOut,
    TransferOut,
    WalletCreate,
    WalletOut,
)
from app.services import idempotency, statements, wallets
from app.services.wallets import WalletView

router = APIRouter(prefix="/wallets", tags=["wallets"])


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found")


def _out(view: WalletView) -> WalletOut:
    w = view.wallet
    return WalletOut(
        id=w.id,
        currency=w.currency,
        account_type=w.account_type,
        nickname=w.nickname,
        status=w.status,
        created_at=w.created_at,
        balance=view.balance,
        daily_limit=view.daily_limit,
        sent_today=view.sent_today,
        goal_amount=w.goal_amount,
        goal_on=w.goal_on,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_wallet(body: WalletCreate, user: CurrentUser, session: SessionDep) -> WalletOut:
    """Open an account: checking or savings, with an optional nickname. Up to 5 each."""
    try:
        view = wallets.create(session, user.id, body.currency, body.account_type, body.nickname)
    except wallets.AccountLimitError:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "account_limit",
            f"You can have up to {wallets.MAX_ACCOUNTS} accounts",
        ) from None
    return _out(view)


@router.get("")
def list_wallets(user: CurrentUser, session: SessionDep) -> list[WalletOut]:
    return [_out(view) for view in wallets.list_for_user(session, user.id)]


@router.get("/{wallet_id}/recipient", dependencies=[Depends(limit_recipient_lookups)])
def recipient(wallet_id: int, user: CurrentUser, session: SessionDep) -> RecipientOut:
    """Who this wallet belongs to, to check before sending money ("Sara B.").

    Any logged-in user can ask about any wallet: that is the point. So the answer holds
    only a short name, and lookups are rate-limited per user.
    """
    try:
        found = wallets.recipient(session, wallet_id)
    except wallets.RecipientNotFoundError:
        raise ApiError(
            status.HTTP_404_NOT_FOUND, "recipient_not_found", "No wallet has this number"
        ) from None
    return RecipientOut(wallet_id=found.wallet_id, currency=found.currency, name=found.name)


@router.get("/{wallet_id}")
def get_wallet(wallet_id: int, user: CurrentUser, session: SessionDep) -> WalletOut:
    try:
        return _out(wallets.view(session, user.id, wallet_id))
    except wallets.WalletNotFoundError:
        raise _not_found() from None


@router.put("/{wallet_id}/goal")
def set_goal(
    wallet_id: int, body: GoalRequest, user: CurrentUser, session: SessionDep
) -> WalletOut:
    """Set a savings goal on one of your savings accounts: an amount, and optionally a date."""
    try:
        return _out(wallets.set_goal(session, user.id, wallet_id, body.amount, body.target_on))
    except wallets.WalletNotFoundError:
        raise _not_found() from None
    except wallets.NotSavingsError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "not_a_savings_account",
            "Goals are for savings accounts",
        ) from None
    except wallets.GoalDateError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "goal_date_in_past",
            "The goal date must be in the future",
        ) from None


@router.delete("/{wallet_id}/goal")
def remove_goal(wallet_id: int, user: CurrentUser, session: SessionDep) -> WalletOut:
    try:
        return _out(wallets.set_goal(session, user.id, wallet_id, None, None))
    except wallets.WalletNotFoundError:
        raise _not_found() from None
    except wallets.NotSavingsError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "not_a_savings_account",
            "Goals are for savings accounts",
        ) from None


@router.post(
    "/{wallet_id}/deposits", status_code=status.HTTP_201_CREATED, response_model=TransferOut
)
def deposit(
    wallet_id: int,
    body: DepositRequest,
    user: CurrentUser,
    session: SessionDep,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    """Simulated deposit (no real bank): adds money to your wallet.

    Retrying with the same `Idempotency-Key` returns the first response and adds nothing.
    """
    request_hash = idempotency.fingerprint(
        "POST", f"/wallets/{wallet_id}/deposits", body.model_dump(mode="json")
    )
    try:
        return run_idempotent(
            session,
            user.id,
            idempotency_key,
            request_hash,
            lambda save_key: wallets.deposit(
                session, user.id, wallet_id, body.amount, before_commit=save_key
            ),
        )
    except wallets.WalletNotFoundError:
        raise _not_found() from None
    except wallets.WalletNotActiveError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "wallet_not_active", "Wallet is not active"
        ) from None


@router.get(
    "/{wallet_id}/statement",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def statement(
    wallet_id: int,
    user: CurrentUser,
    session: SessionDep,
    month: Annotated[str, Query(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$", description="YYYY-MM")],
) -> Response:
    """A PDF statement of one month: opening balance, every movement, closing balance."""
    try:
        built = statements.build(session, user.id, wallet_id, month)
    except wallets.WalletNotFoundError:
        raise _not_found() from None
    return Response(
        statements.render(built),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="atlas-{wallet_id:04d}-{month}.pdf"',
            "Cache-Control": "no-store",  # bank statements stay out of shared caches
        },
    )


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
