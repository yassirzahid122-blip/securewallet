from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import db

Headers = dict[str, str]


@pytest.fixture
def ali(make_user: Callable[[str], Headers]) -> Headers:
    return make_user("ali@example.com")


@pytest.fixture
def sara(make_user: Callable[[str], Headers]) -> Headers:
    return make_user("sara@example.com")


def _error(response: httpx.Response) -> dict[str, str]:
    """The error body without its request id, which differs on every request."""
    error = dict(response.json()["error"])
    error.pop("request_id")
    return error


def _wallet(client: TestClient, headers: Headers) -> int:
    response = client.post("/wallets", json={"currency": "MAD"}, headers=headers)
    assert response.status_code == 201
    return int(response.json()["id"])


def _deposit(client: TestClient, headers: Headers, wallet_id: int, amount: object) -> int:
    response = client.post(
        f"/wallets/{wallet_id}/deposits", json={"amount": amount}, headers=headers
    )
    return response.status_code


def test_new_wallet_starts_at_zero(client: TestClient, ali: Headers) -> None:
    response = client.post("/wallets", json={"currency": "MAD"}, headers=ali)

    assert response.status_code == 201
    body = response.json()
    assert body["currency"] == "MAD"
    assert body["status"] == "active"
    assert body["balance"] == 0


def test_a_user_can_open_checking_and_savings_accounts(client: TestClient, ali: Headers) -> None:
    _wallet(client, ali)
    response = client.post(
        "/wallets",
        json={"currency": "MAD", "account_type": "savings", "nickname": "  Trip to Japan "},
        headers=ali,
    )

    assert response.status_code == 201
    assert response.json()["account_type"] == "savings"
    assert response.json()["nickname"] == "Trip to Japan"
    accounts = client.get("/wallets", headers=ali).json()
    assert [a["account_type"] for a in accounts] == ["checking", "savings"]


def test_at_most_five_accounts(client: TestClient, ali: Headers) -> None:
    for _ in range(5):
        _wallet(client, ali)

    response = client.post("/wallets", json={"currency": "MAD"}, headers=ali)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "account_limit"


def test_the_limit_holds_when_accounts_are_opened_at_the_same_moment(
    live_server: str, ali: Headers
) -> None:
    # Ten requests at once, from real threads: only five may succeed.
    def open_one(_: int) -> int:
        return httpx.post(
            f"{live_server}/wallets", json={"currency": "MAD"}, headers=ali, timeout=30
        ).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        codes = list(pool.map(open_one, range(10)))

    assert sorted(codes) == [201] * 5 + [409] * 5


def test_unknown_account_types_are_refused(client: TestClient, ali: Headers) -> None:
    response = client.post(
        "/wallets", json={"currency": "MAD", "account_type": "crypto"}, headers=ali
    )

    assert response.status_code == 422


def test_unsupported_currency_is_rejected(client: TestClient, ali: Headers) -> None:
    assert client.post("/wallets", json={"currency": "USD"}, headers=ali).status_code == 422


def test_wallet_endpoints_need_a_token(client: TestClient) -> None:
    assert client.get("/wallets").status_code == 401
    assert client.post("/wallets", json={"currency": "MAD"}).status_code == 401


def test_deposits_add_up_in_the_balance(client: TestClient, ali: Headers) -> None:
    wallet_id = _wallet(client, ali)

    assert _deposit(client, ali, wallet_id, 10_000) == 201  # 100.00 MAD
    assert _deposit(client, ali, wallet_id, 2_550) == 201  # 25.50 MAD

    assert client.get(f"/wallets/{wallet_id}", headers=ali).json()["balance"] == 12_550
    assert client.get("/wallets", headers=ali).json()[0]["balance"] == 12_550


def test_deposit_amount_must_be_whole_positive_centimes(client: TestClient, ali: Headers) -> None:
    wallet_id = _wallet(client, ali)

    for bad in (0, -100, 10.5, "100", True):
        assert _deposit(client, ali, wallet_id, bad) == 422
    assert client.get(f"/wallets/{wallet_id}", headers=ali).json()["balance"] == 0


def test_history_lists_deposits_newest_first(client: TestClient, ali: Headers) -> None:
    wallet_id = _wallet(client, ali)
    _deposit(client, ali, wallet_id, 100)
    _deposit(client, ali, wallet_id, 200)

    history = client.get(f"/wallets/{wallet_id}/history", headers=ali).json()

    assert [item["amount"] for item in history] == [200, 100]
    assert {item["kind"] for item in history} == {"deposit"}
    assert history[0]["counterparty_wallet_id"] is None


def test_history_is_paginated(client: TestClient, ali: Headers) -> None:
    wallet_id = _wallet(client, ali)
    for amount in (1, 2, 3):
        _deposit(client, ali, wallet_id, amount)

    page = client.get(f"/wallets/{wallet_id}/history?limit=2&offset=1", headers=ali).json()

    assert [item["amount"] for item in page] == [2, 1]
    assert client.get(f"/wallets/{wallet_id}/history?limit=500", headers=ali).status_code == 422


def test_another_users_wallet_looks_like_it_does_not_exist(
    client: TestClient, ali: Headers, sara: Headers
) -> None:
    alis_wallet = _wallet(client, ali)
    _deposit(client, ali, alis_wallet, 5_000)

    assert client.get(f"/wallets/{alis_wallet}", headers=sara).status_code == 404
    assert client.get(f"/wallets/{alis_wallet}/history", headers=sara).status_code == 404
    assert _deposit(client, sara, alis_wallet, 100) == 404
    assert client.get("/wallets/999999", headers=sara).status_code == 404
    # Same answer for "not yours" and "does not exist": nothing to learn by guessing ids.
    assert _error(client.get(f"/wallets/{alis_wallet}", headers=sara)) == _error(
        client.get("/wallets/999999", headers=sara)
    )


def test_deposit_into_a_frozen_wallet_is_refused(client: TestClient, ali: Headers) -> None:
    wallet_id = _wallet(client, ali)
    with db.get_engine().begin() as connection:
        connection.execute(
            text("UPDATE wallets SET status = 'frozen' WHERE id = :id"), {"id": wallet_id}
        )

    assert _deposit(client, ali, wallet_id, 100) == 409


def test_each_deposit_writes_two_entries_that_sum_to_zero(client: TestClient, ali: Headers) -> None:
    wallet_id = _wallet(client, ali)
    _deposit(client, ali, wallet_id, 700)
    _deposit(client, ali, wallet_id, 300)

    with db.get_engine().connect() as connection:
        per_transfer = connection.execute(
            text("SELECT count(*), sum(amount) FROM ledger_entries GROUP BY transfer_id")
        ).all()
        system_balance = connection.execute(
            text(
                "SELECT sum(e.amount) FROM ledger_entries e "
                "JOIN wallets w ON w.id = e.wallet_id WHERE w.kind = 'system'"
            )
        ).scalar_one()

    assert per_transfer == [(2, 0), (2, 0)]
    assert system_balance == -1_000  # the outside world gave exactly what was deposited


@pytest.mark.parametrize(
    "statement",
    ["UPDATE ledger_entries SET amount = 999999", "DELETE FROM ledger_entries"],
)
def test_the_database_refuses_to_change_ledger_rows(
    client: TestClient, ali: Headers, statement: str
) -> None:
    _deposit(client, ali, _wallet(client, ali), 500)

    with pytest.raises(DBAPIError, match="insert-only"), db.get_engine().begin() as connection:
        connection.execute(text(statement))
