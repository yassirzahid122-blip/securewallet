"""Money requests: ask someone to pay you, and pay or decline what you're asked."""

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.transfers import TRANSFER_ERRORS, transfer_error
from app.schemas.requests import PayRequestIn, RequestIn, RequestOut
from app.services import requests, wallets
from app.services.requests import RequestView

router = APIRouter(prefix="/requests", tags=["money requests"])


def _out(view: RequestView, user_id: int) -> RequestOut:
    r = view.request
    return RequestOut(
        id=r.id,
        direction="incoming" if r.payer_id == user_id else "outgoing",
        requester_name=view.requester_name,
        payer_name=view.payer_name,
        to_wallet_id=r.to_wallet_id,
        amount=r.amount,
        note=r.note,
        status=r.status,
        transfer_id=r.transfer_id,
        created_at=r.created_at,
        resolved_at=r.resolved_at,
    )


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "request_not_found", "Request not found")


def _not_pending() -> ApiError:
    return ApiError(
        status.HTTP_409_CONFLICT, "request_not_pending", "This request was already answered"
    )


@router.post("", status_code=status.HTTP_201_CREATED)
def create_request(body: RequestIn, user: CurrentUser, session: SessionDep) -> RequestOut:
    """Ask the owner of an account to pay you. They see your short name, not your email."""
    try:
        view = requests.create(
            session, user.id, body.to_wallet_id, body.payer_wallet_id, body.amount, body.note
        )
    except wallets.WalletNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found") from None
    except requests.RequestPayerError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_payer",
            "No other customer has this account number",
        ) from None
    except requests.RequestLimitError:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "request_limit",
            f"You can have up to {requests.MAX_PENDING} requests waiting for an answer",
        ) from None
    return _out(view, user.id)


@router.get("")
def list_requests(user: CurrentUser, session: SessionDep) -> list[RequestOut]:
    """Requests you sent and requests sent to you, newest first."""
    return [_out(v, user.id) for v in requests.list_for_user(session, user.id)]


@router.post("/{request_id}/pay")
def pay_request(
    request_id: int, body: PayRequestIn, user: CurrentUser, session: SessionDep
) -> RequestOut:
    """Pay a request from one of your accounts. A request is paid at most once."""
    try:
        view = requests.pay(session, user.id, request_id, body.from_wallet_id)
    except requests.RequestNotFoundError:
        raise _not_found() from None
    except requests.RequestNotPendingError:
        raise _not_pending() from None
    except TRANSFER_ERRORS as error:
        raise transfer_error(error) from None
    return _out(view, user.id)


@router.post("/{request_id}/decline")
def decline_request(request_id: int, user: CurrentUser, session: SessionDep) -> RequestOut:
    try:
        return _out(requests.decline(session, user.id, request_id), user.id)
    except requests.RequestNotFoundError:
        raise _not_found() from None
    except requests.RequestNotPendingError:
        raise _not_pending() from None


@router.post("/{request_id}/cancel")
def cancel_request(request_id: int, user: CurrentUser, session: SessionDep) -> RequestOut:
    try:
        return _out(requests.cancel(session, user.id, request_id), user.id)
    except requests.RequestNotFoundError:
        raise _not_found() from None
    except requests.RequestNotPendingError:
        raise _not_pending() from None
