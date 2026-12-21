"""Live updates: events reach the right person's open page, fast, and only theirs."""

import json
import queue
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import redis
from fastapi.testclient import TestClient

from app import db
from app.config import get_settings
from app.security.tokens import create_access_token
from app.services import checks, events

from .test_checks import deposit

Headers = dict[str, str]


@contextmanager
def listening(live_server: str, headers: Headers) -> Iterator["queue.Queue[dict[str, Any]]"]:
    """Open /events like a browser tab and collect its notifications in a queue."""
    received: queue.Queue[dict[str, Any]] = queue.Queue()
    ready = threading.Event()
    stop = threading.Event()

    def read() -> None:
        with (
            httpx.Client(base_url=live_server, timeout=30) as http,
            http.stream("GET", "/events", headers=headers) as response,
        ):
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            for line in response.iter_lines():
                ready.set()
                if stop.is_set():
                    return
                if line.startswith("data: "):
                    received.put(json.loads(line[6:]))

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    assert ready.wait(10), "the stream never opened"
    time.sleep(0.2)  # the subscription is made just before the first line is sent
    try:
        yield received
    finally:
        stop.set()


def _wallet(client: TestClient, headers: Headers, deposit_amount: int = 0) -> int:
    wallet_id = int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])
    if deposit_amount:
        client.post(
            f"/wallets/{wallet_id}/deposits", json={"amount": deposit_amount}, headers=headers
        )
    return wallet_id


def _user_id(client: TestClient, headers: Headers) -> int:
    return int(client.get("/auth/me", headers=headers).json()["id"])


def test_a_check_approval_reaches_the_open_page_within_two_seconds(
    client: TestClient, make_user: Callable[[str], Headers], live_server: str
) -> None:
    ali = make_user("ali@example.com")
    wallet = _wallet(client, ali)
    check_id = deposit(client, ali, wallet, amount=150_000).json()["id"]

    with listening(live_server, ali) as received:
        started = time.monotonic()
        with db.get_sessionmaker()() as session:
            checks.approve(session, _user_id(client, ali), check_id)
        event = received.get(timeout=2)
        elapsed = time.monotonic() - started

    assert event["kind"] == "check_approved"
    assert (event["amount"], event["check_id"], event["wallet_id"]) == (150_000, check_id, wallet)
    assert elapsed < 2


def test_money_received_goes_to_the_recipient_only(
    client: TestClient, make_user: Callable[[str], Headers], live_server: str
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    client.patch("/auth/me", json={"full_name": "Ali Alaoui"}, headers=ali)
    alis, saras = _wallet(client, ali, 100_000), _wallet(client, sara)
    savings = _wallet(client, ali)

    with listening(live_server, sara) as for_sara, listening(live_server, ali) as for_ali:
        body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 25_000, "note": "Dinner"}
        assert client.post("/transfers", json=body, headers=ali).status_code == 201
        own = {"from_wallet_id": alis, "to_wallet_id": savings, "amount": 1_000}
        assert client.post("/transfers", json=own, headers=ali).status_code == 201
        event = for_sara.get(timeout=2)
        time.sleep(0.5)

    assert event == {
        **event,
        "kind": "money_received",
        "amount": 25_000,
        "name": "Ali A.",
        "note": "Dinner",
    }
    assert for_sara.empty()  # nothing more
    assert for_ali.empty()  # the sender and moves between own accounts announce nothing


def test_requests_announce_themselves_once_each_way(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _wallet(client, ali), _wallet(client, sara, 100_000)
    body = {"to_wallet_id": alis, "payer_wallet_id": saras, "amount": 15_000}
    request_id = client.post("/requests", json=body, headers=ali).json()["id"]
    client.post(f"/requests/{request_id}/pay", json={"from_wallet_id": saras}, headers=sara)

    for_ali = [e["kind"] for e in client.get("/notifications", headers=ali).json()]
    for_sara = [e["kind"] for e in client.get("/notifications", headers=sara).json()]

    assert for_ali == ["request_paid"]  # not also "money_received" for the same money
    assert for_sara == ["request_received"]


def test_the_bell_keeps_the_latest_twenty_newest_first(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _wallet(client, ali, 1_000_000), _wallet(client, sara)
    for amount in range(1, 23):
        body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": amount}
        client.post("/transfers", json=body, headers=ali)

    bell = client.get("/notifications", headers=sara).json()

    assert [e["amount"] for e in bell] == list(range(22, 2, -1))
    assert client.get("/notifications", headers=ali).json() == []


def test_the_stream_needs_a_valid_token(live_server: str) -> None:
    with httpx.Client(base_url=live_server) as http:
        assert http.get("/events").status_code == 401
        assert http.get("/events", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_the_stream_ends_when_its_token_expires(
    client: TestClient, make_user: Callable[[str], Headers], live_server: str
) -> None:
    ali_id = _user_id(client, make_user("ali@example.com"))
    lifetime = timedelta(minutes=get_settings().access_token_minutes)
    almost_expired = create_access_token(
        ali_id, now=datetime.now(UTC) - lifetime + timedelta(seconds=2)
    )

    started = time.monotonic()
    with (
        httpx.Client(base_url=live_server, timeout=30) as http,
        http.stream(
            "GET", "/events", headers={"Authorization": f"Bearer {almost_expired}"}
        ) as response,
    ):
        assert response.status_code == 200
        for _ in response.iter_lines():
            pass  # read until the server closes the stream

    assert time.monotonic() - started < 6


def test_a_payment_still_goes_through_when_redis_is_down(
    client: TestClient, make_user: Callable[[str], Headers], monkeypatch: pytest.MonkeyPatch
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _wallet(client, ali, 10_000), _wallet(client, sara)
    dead = redis.Redis(port=1, socket_connect_timeout=0.1)
    monkeypatch.setattr(events, "get_redis", lambda: dead)

    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 1_000}
    response = client.post("/transfers", json=body, headers=ali)

    assert response.status_code == 201
    assert events.recent(1) == []
