"""Phase 3 "Done when": a burst of transfers creates an alert. Plus the other two rules."""

import logging
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.config import get_settings
from app.services import fraud
from tests.integration.conftest import PASSWORD

Headers = dict[str, str]


def _alerts() -> list[dict[str, Any]]:
    with db.get_engine().connect() as connection:
        rows = connection.execute(
            text("SELECT rule, wallet_id, transfer_id, details FROM fraud_alerts ORDER BY id")
        ).mappings()
        return [dict(row) for row in rows]


@pytest.fixture
def wallets(client: TestClient, make_user: Callable[[str], Headers]) -> tuple[Headers, int, int]:
    """Ali with 10,000.00 MAD, and Sara's empty wallet."""
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis = client.post("/wallets", json={"currency": "MAD"}, headers=ali).json()["id"]
    saras = client.post("/wallets", json={"currency": "MAD"}, headers=sara).json()["id"]
    client.post(f"/wallets/{alis}/deposits", json={"amount": 1_000_000}, headers=ali)
    return ali, alis, saras


def _send(client: TestClient, headers: Headers, source: int, target: int, amount: int) -> int:
    response = client.post(
        "/transfers",
        json={"from_wallet_id": source, "to_wallet_id": target, "amount": amount},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    transfer_id: int = response.json()["id"]
    return transfer_id


def test_five_transfers_in_a_minute_raise_nothing(
    client: TestClient, wallets: tuple[Headers, int, int]
) -> None:
    ali, alis, saras = wallets

    for _ in range(5):
        _send(client, ali, alis, saras, 100)

    assert _alerts() == []


def test_a_burst_of_transfers_raises_one_alert(
    client: TestClient, wallets: tuple[Headers, int, int]
) -> None:
    ali, alis, saras = wallets

    ids = [_send(client, ali, alis, saras, 100) for _ in range(8)]

    alerts = _alerts()
    assert len(alerts) == 1  # the 6th transfer raised it; the 7th and 8th add no copies
    assert alerts[0]["rule"] == "velocity"
    assert alerts[0]["wallet_id"] == alis
    assert alerts[0]["transfer_id"] == ids[5]
    assert alerts[0]["details"] == {"transfers_last_minute": 6, "limit": 5}


def test_moving_money_between_your_own_accounts_raises_nothing(
    client: TestClient, wallets: tuple[Headers, int, int]
) -> None:
    ali, alis, _ = wallets
    savings = client.post(
        "/wallets", json={"currency": "MAD", "account_type": "savings"}, headers=ali
    ).json()["id"]

    for _ in range(8):  # a burst that would raise a velocity alert to someone else
        _send(client, ali, alis, savings, 100)

    assert _alerts() == []


def test_an_amount_far_above_the_usual_raises_an_alert(
    client: TestClient, wallets: tuple[Headers, int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "fraud_velocity_limit", 100)  # this test isn't a burst
    ali, alis, saras = wallets
    for _ in range(5):
        _send(client, ali, alis, saras, 20_000)  # usually 200.00 MAD

    _send(client, ali, alis, saras, 90_000)  # 4.5x the usual: below the 5x factor
    # The average is now (5 x 20,000 + 90,000) / 6 = 31,667 centimes; 200,000 is 6.3x.
    unusual = _send(client, ali, alis, saras, 200_000)

    alerts = _alerts()
    assert [a["rule"] for a in alerts] == ["unusual_amount"]
    assert alerts[0]["transfer_id"] == unusual
    assert alerts[0]["details"] == {"amount": 200_000, "average": 31_667}


def test_little_history_means_no_unusual_amount_alert(
    client: TestClient, wallets: tuple[Headers, int, int]
) -> None:
    ali, alis, saras = wallets
    _send(client, ali, alis, saras, 100)

    _send(client, ali, alis, saras, 150_000)

    assert _alerts() == []


def _login_from(client: TestClient, email: str, user_agent: str) -> Headers:
    token = client.post(
        "/auth/login",
        data={"username": email, "password": PASSWORD},
        headers={"User-Agent": user_agent},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}", "User-Agent": user_agent}


def _age_devices(days: int) -> None:
    with db.get_engine().begin() as connection:
        connection.execute(
            text("UPDATE user_devices SET first_seen_at = now() - make_interval(days => :d)"),
            {"d": days},
        )


def test_a_large_transfer_from_a_new_device_raises_an_alert(
    client: TestClient, wallets: tuple[Headers, int, int]
) -> None:
    _, alis, saras = wallets
    phone = _login_from(client, "ali@example.com", "phone/1.0")
    _age_devices(30)  # Ali has used her phone (and the test client) for a month
    laptop = _login_from(client, "ali@example.com", "new-laptop/2.0")

    from_phone = _send(client, phone, alis, saras, 250_000)
    small_from_laptop = _send(client, laptop, alis, saras, 1_000)
    large_from_laptop = _send(client, laptop, alis, saras, 250_000)

    alerts = _alerts()
    assert [a["rule"] for a in alerts] == ["new_device_large_transfer"]
    assert alerts[0]["transfer_id"] == large_from_laptop
    assert from_phone and small_from_laptop


def test_a_token_used_from_a_device_that_never_logged_in_counts_as_new(
    client: TestClient, wallets: tuple[Headers, int, int]
) -> None:
    ali, alis, saras = wallets
    _age_devices(30)
    stolen = {**ali, "User-Agent": "someone-elses-machine/9.9"}

    _send(client, stolen, alis, saras, 250_000)

    assert [a["rule"] for a in _alerts()] == ["new_device_large_transfer"]


def test_a_new_accounts_first_device_is_not_new(
    client: TestClient, wallets: tuple[Headers, int, int]
) -> None:
    ali, alis, saras = wallets  # Ali's one and only device was first seen a moment ago

    _send(client, ali, alis, saras, 250_000)

    assert _alerts() == []


def test_a_failing_rule_never_fails_the_transfer(
    client: TestClient,
    wallets: tuple[Headers, int, int],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ali, alis, saras = wallets

    def broken(*args: object) -> None:
        raise RuntimeError("bug in a fraud rule")

    monkeypatch.setattr(fraud, "_velocity", broken)

    with caplog.at_level(logging.ERROR):
        _send(client, ali, alis, saras, 100)

    assert any(r.getMessage() == "fraud rules failed" for r in caplog.records)
    balance = client.get(f"/wallets/{alis}", headers=ali).json()["balance"]
    assert balance == 1_000_000 - 100  # the money moved anyway
