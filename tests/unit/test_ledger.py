import pytest

from app.services.ledger import entries_for


def test_a_movement_writes_two_entries_that_sum_to_zero() -> None:
    entries = entries_for(from_wallet_id=1, to_wallet_id=2, amount=12_345)

    assert entries == [(1, -12_345), (2, 12_345)]
    assert sum(amount for _, amount in entries) == 0


@pytest.mark.parametrize("amount", [1, 99, 100_000_000, 2**40])
def test_entries_always_balance(amount: int) -> None:
    assert sum(a for _, a in entries_for(7, 3, amount)) == 0


@pytest.mark.parametrize("amount", [0, -1, -500])
def test_zero_or_negative_amounts_are_refused(amount: int) -> None:
    with pytest.raises(ValueError, match="positive"):
        entries_for(1, 2, amount)


@pytest.mark.parametrize("amount", [10.5, 10.0, True])
def test_non_integer_amounts_are_refused(amount: object) -> None:
    with pytest.raises(ValueError, match="whole number"):
        entries_for(1, 2, amount)  # type: ignore[arg-type]


def test_same_wallet_is_refused() -> None:
    with pytest.raises(ValueError, match="itself"):
        entries_for(4, 4, 100)
