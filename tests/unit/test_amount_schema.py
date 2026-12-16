import pytest
from pydantic import ValidationError

from app.schemas.wallets import MAX_AMOUNT, DepositRequest


@pytest.mark.parametrize("amount", [1, 100, MAX_AMOUNT])
def test_whole_positive_centimes_are_accepted(amount: int) -> None:
    assert DepositRequest.model_validate({"amount": amount}).amount == amount


@pytest.mark.parametrize(
    "amount",
    [
        0,  # nothing to move
        -100,  # would be a withdrawal in disguise
        10.5,  # not a whole centime
        10.0,  # a float, even if it looks whole
        "1000",  # a string: no silent conversion
        True,  # a boolean is not an amount
        None,
        MAX_AMOUNT + 1,  # over the per-operation cap
    ],
)
def test_anything_else_is_rejected(amount: object) -> None:
    with pytest.raises(ValidationError):
        DepositRequest.model_validate({"amount": amount})
