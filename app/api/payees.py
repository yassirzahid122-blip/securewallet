"""Saved payees: your address book of people you pay."""

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, SessionDep
from app.api.errors import ApiError
from app.schemas.payees import PayeeIn, PayeeOut, PayeeRename
from app.services import payees

router = APIRouter(prefix="/payees", tags=["payees"])


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "payee_not_found", "Payee not found")


@router.get("")
def list_payees(user: CurrentUser, session: SessionDep) -> list[PayeeOut]:
    return [PayeeOut.model_validate(p) for p in payees.list_for_user(session, user.id)]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_payee(body: PayeeIn, user: CurrentUser, session: SessionDep) -> PayeeOut:
    """Save someone's account number under a name you choose."""
    try:
        payee = payees.add(session, user.id, body.wallet_id, body.nickname)
    except payees.PayeeAccountError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_payee_account",
            "No other customer's account has this number",
        ) from None
    except payees.DuplicatePayeeError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "payee_exists", "This account is already a payee"
        ) from None
    except payees.PayeeLimitError:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "payee_limit",
            f"You can save up to {payees.MAX_PAYEES} payees",
        ) from None
    return PayeeOut.model_validate(payee)


@router.patch("/{payee_id}")
def rename_payee(
    payee_id: int, body: PayeeRename, user: CurrentUser, session: SessionDep
) -> PayeeOut:
    try:
        return PayeeOut.model_validate(payees.rename(session, user.id, payee_id, body.nickname))
    except payees.PayeeNotFoundError:
        raise _not_found() from None


@router.delete("/{payee_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_payee(payee_id: int, user: CurrentUser, session: SessionDep) -> None:
    try:
        payees.remove(session, user.id, payee_id)
    except payees.PayeeNotFoundError:
        raise _not_found() from None
