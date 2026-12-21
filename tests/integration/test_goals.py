"""Savings goals on savings accounts."""

from collections.abc import Callable
from datetime import date, timedelta

from fastapi.testclient import TestClient

Headers = dict[str, str]
NEXT_YEAR = (date.today() + timedelta(days=365)).isoformat()


def _open(client: TestClient, headers: Headers, kind: str) -> int:
    body = {"currency": "MAD", "account_type": kind, "nickname": "Trip to Japan"}
    return int(client.post("/wallets", json=body, headers=headers).json()["id"])


def test_set_and_remove_a_goal(client: TestClient, make_user: Callable[[str], Headers]) -> None:
    ali = make_user("ali@example.com")
    savings = _open(client, ali, "savings")

    goal = client.put(
        f"/wallets/{savings}/goal", json={"amount": 1_500_000, "target_on": NEXT_YEAR}, headers=ali
    )
    removed = client.delete(f"/wallets/{savings}/goal", headers=ali)

    assert (goal.json()["goal_amount"], goal.json()["goal_on"]) == (1_500_000, NEXT_YEAR)
    assert (removed.json()["goal_amount"], removed.json()["goal_on"]) == (None, None)


def test_goals_are_for_your_own_savings_accounts_and_future_dates(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, eve = make_user("ali@example.com"), make_user("eve@example.com")
    checking, savings = _open(client, ali, "checking"), _open(client, ali, "savings")

    def code(wallet_id: int, body: dict[str, object], headers: Headers) -> str:
        response = client.put(f"/wallets/{wallet_id}/goal", json=body, headers=headers)
        return str(response.json()["error"]["code"])

    assert code(checking, {"amount": 100}, ali) == "not_a_savings_account"
    assert code(savings, {"amount": 100}, eve) == "wallet_not_found"
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    assert code(savings, {"amount": 100, "target_on": yesterday}, ali) == "goal_date_in_past"
    assert code(savings, {"amount": -5}, ali) == "validation_error"
