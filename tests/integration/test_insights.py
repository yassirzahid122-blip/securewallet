"""Spending insights for one month, across all of a customer's accounts."""

from collections.abc import Callable

from fastapi.testclient import TestClient

Headers = dict[str, str]


def _open(client: TestClient, headers: Headers, deposit: int = 0, kind: str = "checking") -> int:
    body = {"currency": "MAD", "account_type": kind}
    wallet_id = int(client.post("/wallets", json=body, headers=headers).json()["id"])
    if deposit:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": deposit}, headers=headers)
    return wallet_id


def _send(
    client: TestClient, headers: Headers, source: int, target: int, amount: int, note: str
) -> None:
    body = {"from_wallet_id": source, "to_wallet_id": target, "amount": amount, "note": note}
    assert client.post("/transfers", json=body, headers=headers).status_code == 201


def test_this_months_money_grouped_by_category(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, karim = make_user("ali@example.com"), make_user("karim@example.com")
    checking, savings = _open(client, ali, 1_000_000), _open(client, ali, kind="savings")
    karims = _open(client, karim, 100_000)
    _send(client, ali, checking, karims, 400_000, "Rent")
    _send(client, ali, checking, karims, 30_000, "Dinner at Café Clock")
    _send(client, ali, checking, savings, 200_000, "Monthly saving")  # own account: left out
    _send(client, karim, karims, checking, 50_000, "Paying back the loan")
    card = client.post(f"/wallets/{checking}/card", headers=ali).json()["id"]
    client.post(
        f"/cards/{card}/payments", json={"merchant": "Marjane", "amount": 20_000}, headers=ali
    )

    summary = client.get("/insights", headers=ali).json()

    assert summary["money_in"] == 1_000_000 + 50_000  # the deposit and Karim's payment
    assert summary["money_out"] == 450_000
    assert summary["categories"] == [
        {"name": "Housing", "amount": 400_000, "count": 1},
        {"name": "Food and drink", "amount": 50_000, "count": 2},
    ]


def test_another_month_and_a_bad_month(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    _open(client, ali, 10_000)

    old = client.get("/insights", params={"month": "2020-01"}, headers=ali).json()
    bad = client.get("/insights", params={"month": "2020-13"}, headers=ali)

    assert (old["money_in"], old["money_out"], old["categories"]) == (0, 0, [])
    assert bad.status_code == 422


def test_only_your_own_payments_count(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara, eve = (make_user(f"{n}@example.com") for n in ("ali", "sara", "eve"))
    _send(client, ali, _open(client, ali, 100_000), _open(client, sara), 10_000, "Coffee")

    assert client.get("/insights", headers=eve).json()["money_out"] == 0
