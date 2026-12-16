from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db

Headers = dict[str, str]


def _count(sql: str) -> int:
    with db.get_engine().connect() as connection:
        return int(connection.execute(text(sql)).scalar_one())


@pytest.fixture
def ali(make_user: Callable[[str], Headers]) -> Headers:
    return make_user("ali@example.com")


@pytest.fixture
def sara(make_user: Callable[[str], Headers]) -> Headers:
    return make_user("sara@example.com")


def _wallet(client: TestClient, headers: Headers) -> int:
    return int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])


def _balance(client: TestClient, headers: Headers, wallet_id: int) -> int:
    return int(client.get(f"/wallets/{wallet_id}", headers=headers).json()["balance"])


def _deposit(
    client: TestClient, headers: Headers, wallet_id: int, amount: int, key: str
) -> httpx.Response:
    return client.post(
        f"/wallets/{wallet_id}/deposits",
        json={"amount": amount},
        headers={**headers, "Idempotency-Key": key},
    )


def _transfer(
    client: TestClient, headers: Headers, body: dict[str, int], key: str
) -> httpx.Response:
    return client.post("/transfers", json=body, headers={**headers, "Idempotency-Key": key})


def test_retried_deposit_adds_money_once(client: TestClient, ali: Headers) -> None:
    wallet = _wallet(client, ali)

    first = _deposit(client, ali, wallet, 10_000, "deposit-key-1")
    retry = _deposit(client, ali, wallet, 10_000, "deposit-key-1")

    assert first.status_code == retry.status_code == 201
    assert retry.json() == first.json()  # the very same transfer id and timestamp
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert _balance(client, ali, wallet) == 10_000


def test_retried_transfer_moves_money_once(client: TestClient, ali: Headers, sara: Headers) -> None:
    alis, saras = _wallet(client, ali), _wallet(client, sara)
    _deposit(client, ali, alis, 10_000, "fund")
    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 3_000}

    responses = [_transfer(client, ali, body, "pay-sara-once") for _ in range(5)]

    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["id"] for r in responses}) == 1
    assert _balance(client, ali, alis) == 7_000
    assert _balance(client, sara, saras) == 3_000
    assert _count("SELECT count(*) FROM transfers WHERE kind = 'transfer'") == 1


def test_different_keys_are_different_payments(client: TestClient, ali: Headers) -> None:
    wallet = _wallet(client, ali)

    _deposit(client, ali, wallet, 500, "key-a")
    _deposit(client, ali, wallet, 500, "key-b")

    assert _balance(client, ali, wallet) == 1_000


def test_same_key_with_a_different_request_is_refused(client: TestClient, ali: Headers) -> None:
    wallet = _wallet(client, ali)
    _deposit(client, ali, wallet, 500, "reused-key")

    different_amount = _deposit(client, ali, wallet, 900, "reused-key")

    assert different_amount.status_code == 422
    assert _balance(client, ali, wallet) == 500


def test_same_key_on_another_endpoint_is_refused(
    client: TestClient, ali: Headers, sara: Headers
) -> None:
    alis, saras = _wallet(client, ali), _wallet(client, sara)
    _deposit(client, ali, alis, 500, "shared-key")

    response = _transfer(
        client, ali, {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 500}, "shared-key"
    )

    assert response.status_code == 422
    assert _balance(client, ali, alis) == 500


def test_keys_belong_to_one_user(client: TestClient, ali: Headers, sara: Headers) -> None:
    alis, saras = _wallet(client, ali), _wallet(client, sara)

    _deposit(client, ali, alis, 500, "same-key")
    saras_response = _deposit(client, sara, saras, 500, "same-key")

    # Sara's request is her own payment: not refused, and not Ali's saved response.
    assert saras_response.status_code == 201
    assert "Idempotent-Replayed" not in saras_response.headers
    assert _balance(client, sara, saras) == 500


def test_a_refused_payment_can_be_retried_with_the_same_key(
    client: TestClient, ali: Headers, sara: Headers
) -> None:
    alis, saras = _wallet(client, ali), _wallet(client, sara)
    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 1_000}

    # No money yet: refused, and nothing is saved under the key.
    assert _transfer(client, ali, body, "pay-later").status_code == 409
    _deposit(client, ali, alis, 1_000, "top-up")

    # The same key now goes through, because the refused attempt wrote nothing.
    assert _transfer(client, ali, body, "pay-later").status_code == 201
    assert _balance(client, sara, saras) == 1_000


def test_money_requests_need_an_idempotency_key(
    bare_client: TestClient, ali: Headers, sara: Headers
) -> None:
    alis = _wallet(bare_client, ali)

    no_key = bare_client.post(f"/wallets/{alis}/deposits", json={"amount": 100}, headers=ali)
    bad_key = bare_client.post(
        f"/wallets/{alis}/deposits",
        json={"amount": 100},
        headers={**ali, "Idempotency-Key": "spaces are not allowed"},
    )

    assert no_key.status_code == bad_key.status_code == 422
    assert _balance(bare_client, ali, alis) == 0
