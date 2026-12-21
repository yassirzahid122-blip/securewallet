"""Which category a payment falls into."""

import pytest

from app.services.insights import categorize, month_bounds


@pytest.mark.parametrize(
    ("kind", "note", "expected"),
    [
        ("transfer", "Rent", "Housing"),
        ("transfer", "Flat share", "Housing"),
        ("transfer", "Train tickets to Rabat", "Transport"),  # not Going out: Transport first
        ("transfer", "Football tickets, Raja vs Wydad", "Going out"),
        ("transfer", "Dinner at Café Clock", "Food and drink"),
        ("card", "Marjane", "Food and drink"),
        ("transfer", "Internet bill share", "Bills"),
        ("transfer", "Birthday gift", "Gifts"),
        ("card", "Zara", "Shopping"),
        ("transfer", "Paying back the loan", "Other people"),
        ("transfer", None, "Other people"),
        ("transfer", "Brentford shirt", "Other people"),  # "rent" only at a word's start
    ],
)
def test_categorize(kind: str, note: str | None, expected: str) -> None:
    assert categorize(kind, note) == expected


def test_month_bounds_cross_the_new_year() -> None:
    start, end = month_bounds("2026-12")
    assert (start.isoformat(), end.isoformat()) == (
        "2026-12-01T00:00:00+00:00",
        "2027-01-01T00:00:00+00:00",
    )
