"""Many requests at the same instant, over real HTTP, against a real server and database."""

import threading
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.config import get_settings

Headers = dict[str, str]


def _sql(query: str, **params: object) -> list[tuple[int, ...]]:
    with db.get_engine().connect() as connection:
        return [tuple(row) for row in connection.execute(text(query), params).all()]


def _fire_at_once(
    base_url: str, requests: list[tuple[Headers, dict[str, int], str]]
) -> list[httpx.Response]:
    """Send POST /transfers from one thread per request, all released at the same instant."""
    barrier = threading.Barrier(len(requests))
    # One client shared by all threads (httpx clients are thread-safe), with room for one
    # connection per request so none of them queues on the client side.
    limits = httpx.Limits(max_connections=len(requests), max_keepalive_connections=0)

    with httpx.Client(base_url=base_url, timeout=60, limits=limits) as http:

        def send(job: tuple[Headers, dict[str, int], str]) -> httpx.Response:
            headers, body, key = job
            barrier.wait()  # every thread waits here until all are ready, then all go
            return http.post("/transfers", json=body, headers={**headers, "Idempotency-Key": key})

        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            return list(pool.map(send, requests))


def _open_wallet(client: TestClient, headers: Headers, deposit: int = 0) -> int:
    wallet_id = int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])
    if deposit:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": deposit}, headers=headers)
    return wallet_id


@pytest.fixture(autouse=True)
def no_transfer_rate_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests fire hundreds of transfers from one user on purpose, to test locking.
    The per-user rate limit would stop them first, so it is lifted here."""
    monkeypatch.setattr(get_settings(), "transfers_per_minute", 10**6)


def test_200_transfers_at_once_from_one_wallet_never_overdraw(
    client: TestClient, make_user: Callable[[str], Headers], live_server: str
) -> None:
    payer = make_user("payer@example.com")
    source = _open_wallet(client, payer, deposit=10_000)  # 100.00 MAD
    recipients = [_open_wallet(client, make_user(f"r{i}@example.com")) for i in range(4)]

    jobs = [
        (
            payer,
            {"from_wallet_id": source, "to_wallet_id": recipients[i % 4], "amount": 100},
            str(uuid.uuid4()),
        )
        for i in range(200)
    ]
    responses = _fire_at_once(live_server, jobs)

    # 100.00 MAD pays for exactly 100 transfers of 1.00 MAD; the other 100 are refused.
    assert Counter(r.status_code for r in responses) == {201: 100, 409: 100}
    assert _sql(
        "SELECT coalesce(sum(amount), 0) FROM ledger_entries WHERE wallet_id = :w", w=source
    ) == [(0,)]

    # Replay the wallet's ledger in order: the running balance never went below zero.
    lowest = _sql(
        "SELECT min(running) FROM (SELECT sum(amount) OVER (ORDER BY id) AS running "
        "FROM ledger_entries WHERE wallet_id = :w) AS history",
        w=source,
    )
    assert lowest[0][0] >= 0

    # Nothing created or lost: the recipients received exactly what left the payer.
    received = _sql(
        "SELECT coalesce(sum(amount), 0) FROM ledger_entries WHERE wallet_id = ANY(:ids)",
        ids=recipients,
    )
    assert received == [(10_000,)]


def test_same_key_sent_20_times_at_once_pays_once(
    client: TestClient, make_user: Callable[[str], Headers], live_server: str
) -> None:
    payer = make_user("payer@example.com")
    source = _open_wallet(client, payer, deposit=10_000)
    target = _open_wallet(client, make_user("payee@example.com"))
    body = {"from_wallet_id": source, "to_wallet_id": target, "amount": 2_500}

    responses = _fire_at_once(live_server, [(payer, body, "one-payment-key")] * 20)

    assert {r.status_code for r in responses} == {201}
    assert len({r.json()["id"] for r in responses}) == 1  # everyone got the same transfer
    assert sum(r.headers.get("Idempotent-Replayed") == "true" for r in responses) == 19
    assert _sql("SELECT count(*) FROM transfers WHERE kind = 'transfer'") == [(1,)]
    assert _sql("SELECT sum(amount) FROM ledger_entries WHERE wallet_id = :w", w=target) == [
        (2_500,)
    ]
