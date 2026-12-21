"""Virtual debit cards: freeze, per-payment limit, and simulated card payments."""

from collections.abc import Callable

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db

Headers = dict[str, str]


def _open(client: TestClient, headers: Headers, deposit: int = 0, kind: str = "checking") -> int:
    body = {"currency": "MAD", "account_type": kind}
    wallet_id = int(client.post("/wallets", json=body, headers=headers).json()["id"])
    if deposit:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": deposit}, headers=headers)
    return wallet_id


def _pay(
    client: TestClient, headers: Headers, card_id: int, amount: int, key: str | None = None
) -> httpx.Response:
    extra = {"Idempotency-Key": key} if key else {}
    body = {"merchant": "Marjane", "amount": amount}
    return client.post(f"/cards/{card_id}/payments", json=body, headers={**headers, **extra})


def _code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


def test_a_card_payment_leaves_the_account_and_shows_in_its_history(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    checking = _open(client, ali, 100_000)
    card = client.post(f"/wallets/{checking}/card", headers=ali).json()

    paid = _pay(client, ali, card["id"], 25_000)
    history = client.get(f"/wallets/{checking}/history", headers=ali).json()

    assert set(card) == {"id", "wallet_id", "last4", "expires_on", "status", "payment_limit"}
    assert len(card["last4"]) == 4 and card["last4"].isdigit()
    assert paid.status_code == 201
    assert client.get(f"/wallets/{checking}", headers=ali).json()["balance"] == 75_000
    assert (history[0]["kind"], history[0]["amount"], history[0]["note"]) == (
        "card_payment",
        -25_000,
        "Marjane",
    )
    with db.get_engine().connect() as connection:
        assert connection.execute(text("SELECT sum(amount) FROM ledger_entries")).scalar_one() == 0


def test_a_frozen_card_pays_nothing_until_unfrozen(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    checking = _open(client, ali, 100_000)
    card_id = client.post(f"/wallets/{checking}/card", headers=ali).json()["id"]

    client.post(f"/cards/{card_id}/freeze", headers=ali)
    frozen = _pay(client, ali, card_id, 1_000)
    client.post(f"/cards/{card_id}/unfreeze", headers=ali)
    after = _pay(client, ali, card_id, 1_000)

    assert _code(frozen) == "card_frozen"
    assert after.status_code == 201
    assert client.get(f"/wallets/{checking}", headers=ali).json()["balance"] == 99_000


def test_the_per_payment_limit_and_the_balance_are_both_checked(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    checking = _open(client, ali, 50_000)
    card_id = client.post(f"/wallets/{checking}/card", headers=ali).json()["id"]
    client.put(f"/cards/{card_id}/limit", json={"payment_limit": 20_000}, headers=ali)

    assert _code(_pay(client, ali, card_id, 20_001)) == "card_limit_exceeded"
    assert _pay(client, ali, card_id, 20_000).status_code == 201
    client.put(f"/cards/{card_id}/limit", json={"payment_limit": None}, headers=ali)
    assert _code(_pay(client, ali, card_id, 40_000)) == "insufficient_funds"


def test_a_retried_card_payment_pays_once(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    checking = _open(client, ali, 50_000)
    card_id = client.post(f"/wallets/{checking}/card", headers=ali).json()["id"]

    first = _pay(client, ali, card_id, 10_000, key="card-retry-1")
    retry = _pay(client, ali, card_id, 10_000, key="card-retry-1")

    assert retry.json()["id"] == first.json()["id"]
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert client.get(f"/wallets/{checking}", headers=ali).json()["balance"] == 40_000


def test_one_card_per_checking_account_and_none_for_savings(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    checking, savings = _open(client, ali), _open(client, ali, kind="savings")

    assert client.post(f"/wallets/{checking}/card", headers=ali).status_code == 201
    assert _code(client.post(f"/wallets/{checking}/card", headers=ali)) == "card_exists"
    assert _code(client.post(f"/wallets/{savings}/card", headers=ali)) == "not_a_checking_account"


def test_someone_elses_card_looks_like_it_does_not_exist(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, eve = make_user("ali@example.com"), make_user("eve@example.com")
    checking = _open(client, ali, 50_000)
    card_id = client.post(f"/wallets/{checking}/card", headers=ali).json()["id"]

    assert _code(_pay(client, eve, card_id, 1_000)) == "card_not_found"
    assert _code(client.post(f"/cards/{card_id}/freeze", headers=eve)) == "card_not_found"
    assert _code(client.post(f"/wallets/{checking}/card", headers=eve)) == "wallet_not_found"
    assert client.get("/cards", headers=eve).json() == []
