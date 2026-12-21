"""The daily sending limit: how much one account can send to other people in 24 hours."""

import threading
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import get_settings
from app.services import transfers

Headers = dict[str, str]
LIMIT = 2_000_000  # 20,000.00 MAD, the default


@pytest.fixture(autouse=True)
def no_transfer_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "transfers_per_minute", 10**6)


def _open(client: TestClient, headers: Headers, deposit: int = 0, kind: str = "checking") -> int:
    body = {"currency": "MAD", "account_type": kind}
    wallet_id = int(client.post("/wallets", json=body, headers=headers).json()["id"])
    if deposit:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": deposit}, headers=headers)
    return wallet_id


def _send(
    client: TestClient, headers: Headers, source: int, target: int, amount: int
) -> httpx.Response:
    body = {"from_wallet_id": source, "to_wallet_id": target, "amount": amount}
    return client.post("/transfers", json=body, headers=headers)


def test_sending_to_other_people_stops_at_the_daily_limit(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 3 * LIMIT), _open(client, sara)

    first = _send(client, ali, alis, saras, 1_500_000)
    too_much = _send(client, ali, alis, saras, 600_000)
    rest = _send(client, ali, alis, saras, 500_000)  # exactly up to the limit
    one_more = _send(client, ali, alis, saras, 1)

    assert first.status_code == 201
    assert too_much.status_code == 409
    error = too_much.json()["error"]
    assert error["code"] == "daily_limit_exceeded"
    assert "5,000.00 MAD more" in error["message"]
    assert rest.status_code == 201
    assert one_more.json()["error"]["code"] == "daily_limit_exceeded"
    account = client.get(f"/wallets/{alis}", headers=ali).json()
    assert (account["daily_limit"], account["sent_today"]) == (LIMIT, LIMIT)


def test_moving_money_between_your_own_accounts_is_not_limited(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    checking, savings = _open(client, ali, 3 * LIMIT), _open(client, ali, kind="savings")

    assert _send(client, ali, checking, savings, 3 * LIMIT).status_code == 201
    assert client.get(f"/wallets/{checking}", headers=ali).json()["sent_today"] == 0


def test_payments_older_than_24_hours_no_longer_count(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 2 * LIMIT), _open(client, sara)
    ali_id = client.get("/auth/me", headers=ali).json()["id"]
    with db.get_sessionmaker()() as session:
        # Through the service, with a date 25 hours ago (the parameter no route accepts).
        yesterday = datetime.now(UTC) - timedelta(hours=25)
        transfers.transfer(session, ali_id, alis, saras, LIMIT, at=yesterday)

    assert _send(client, ali, alis, saras, LIMIT).status_code == 201


def test_parallel_payments_cannot_get_past_the_limit_together(
    client: TestClient, make_user: Callable[[str], Headers], live_server: str
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 3 * LIMIT), _open(client, sara)
    barrier = threading.Barrier(10)
    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 300_000}

    with httpx.Client(base_url=live_server, timeout=60) as http:

        def send(i: int) -> int:
            barrier.wait()  # all ten go at the same instant
            headers = {**ali, "Idempotency-Key": f"limit-{i}"}
            return http.post("/transfers", json=body, headers=headers).status_code

        with ThreadPoolExecutor(max_workers=10) as pool:
            statuses = list(pool.map(send, range(10)))

    # 6 x 3,000 = 18,000 MAD fits under 20,000; a 7th would pass it. The wallet lock makes
    # each payment count the ones before it, so no two can both see "enough left".
    assert Counter(statuses) == {201: 6, 409: 4}
    assert client.get(f"/wallets/{saras}", headers=sara).json()["balance"] == 1_800_000


def test_an_admin_can_raise_one_accounts_limit_and_put_it_back(
    client: TestClient, make_user: Callable[[str], Headers], admin: Headers
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 3 * LIMIT), _open(client, sara)

    raised = client.put(
        f"/admin/wallets/{alis}/daily-limit", json={"daily_limit": 5_000_000}, headers=admin
    )
    big = _send(client, ali, alis, saras, 2_500_000)
    reset = client.put(
        f"/admin/wallets/{alis}/daily-limit", json={"daily_limit": None}, headers=admin
    )
    after_reset = _send(client, ali, alis, saras, 1)

    assert raised.json() == {"id": alis, "daily_limit": 5_000_000, "custom": True}
    assert big.status_code == 201
    assert reset.json() == {"id": alis, "daily_limit": LIMIT, "custom": False}
    assert after_reset.json()["error"]["code"] == "daily_limit_exceeded"
    actions = [e["action"] for e in client.get("/admin/audit", headers=admin).json()]
    assert actions.count("admin.daily_limit_changed") == 2


def test_customers_cannot_change_a_limit(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")
    alis = _open(client, ali)

    response = client.put(
        f"/admin/wallets/{alis}/daily-limit", json={"daily_limit": 10**8}, headers=ali
    )

    assert response.status_code == 403
