"""Virtual debit cards: issue, freeze, limit, and simulated card payments."""

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.api.idempotency import IdempotencyKeyHeader, run_idempotent
from app.api.transfers import mad
from app.schemas.cards import CardLimitRequest, CardOut, CardPaymentRequest
from app.schemas.wallets import TransferOut
from app.services import cards, idempotency, transfers, wallets

router = APIRouter(tags=["cards"])


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "card_not_found", "Card not found")


@router.get("/cards")
def list_cards(user: CurrentUser, session: SessionDep) -> list[CardOut]:
    return [CardOut.model_validate(c) for c in cards.list_for_user(session, user.id)]


@router.post("/wallets/{wallet_id}/card", status_code=status.HTTP_201_CREATED)
def issue_card(wallet_id: int, user: CurrentUser, session: SessionDep) -> CardOut:
    """Get a virtual debit card for one of your checking accounts (one card each)."""
    try:
        return CardOut.model_validate(cards.issue(session, user.id, wallet_id))
    except wallets.WalletNotFoundError:
        raise ApiError(status.HTTP_404_NOT_FOUND, "wallet_not_found", "Wallet not found") from None
    except cards.NotCheckingError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "not_a_checking_account",
            "Cards are for checking accounts",
        ) from None
    except cards.CardExistsError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "card_exists", "This account already has a card"
        ) from None


def _set_status(session: SessionDep, user_id: int, card_id: int, new: str) -> CardOut:
    try:
        return CardOut.model_validate(cards.set_status(session, user_id, card_id, new))
    except cards.CardNotFoundError:
        raise _not_found() from None


@router.post("/cards/{card_id}/freeze")
def freeze_card(card_id: int, user: CurrentUser, session: SessionDep) -> CardOut:
    """Stop card payments, for a card you can't find. Transfers still work."""
    return _set_status(session, user.id, card_id, "frozen")


@router.post("/cards/{card_id}/unfreeze")
def unfreeze_card(card_id: int, user: CurrentUser, session: SessionDep) -> CardOut:
    return _set_status(session, user.id, card_id, "active")


@router.put("/cards/{card_id}/limit")
def set_card_limit(
    card_id: int, body: CardLimitRequest, user: CurrentUser, session: SessionDep
) -> CardOut:
    """The most one card payment may be (null: no limit)."""
    try:
        return CardOut.model_validate(
            cards.set_limit(session, user.id, card_id, body.payment_limit)
        )
    except cards.CardNotFoundError:
        raise _not_found() from None


@router.post(
    "/cards/{card_id}/payments", status_code=status.HTTP_201_CREATED, response_model=TransferOut
)
def pay_with_card(
    card_id: int,
    body: CardPaymentRequest,
    user: CurrentUser,
    session: SessionDep,
    idempotency_key: IdempotencyKeyHeader,
) -> JSONResponse:
    """A simulated card payment at a shop. Retrying with the same key pays once."""
    request_hash = idempotency.fingerprint(
        "POST", f"/cards/{card_id}/payments", body.model_dump(mode="json")
    )
    try:
        return run_idempotent(
            session,
            user.id,
            idempotency_key,
            request_hash,
            lambda save_key: cards.pay(
                session, user.id, card_id, body.merchant, body.amount, before_commit=save_key
            ),
        )
    except cards.CardNotFoundError:
        raise _not_found() from None
    except cards.CardFrozenError:
        raise ApiError(status.HTTP_409_CONFLICT, "card_frozen", "This card is frozen") from None
    except cards.CardLimitError as error:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "card_limit_exceeded",
            f"This card pays up to {mad(error.limit)} at a time",
        ) from None
    except transfers.InsufficientFundsError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "insufficient_funds", "Insufficient funds"
        ) from None
    except wallets.WalletNotActiveError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "wallet_not_active", "Wallet is not active"
        ) from None
