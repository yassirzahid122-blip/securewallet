"""Scheduled and recurring transfers, and the worker that pays them."""

import threading
from collections.abc import Callable
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.cli import main as cli
from app.services import schedules

Headers = dict[str, str]
TODAY = schedules.today()


def _open(client: TestClient, headers: Headers, deposit: int = 0) -> int:
    wallet_id = int(client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"])
    if deposit:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": deposit}, headers=headers)
    return wallet_id


def _plan(
    client: TestClient,
    headers: Headers,
    source: int,
    target: int,
    amount: int = 10_000,
    frequency: str = "monthly",
    start_on: date = TODAY,
) -> dict[str, object]:
    body = {
        "from_wallet_id": source,
        "to_wallet_id": target,
        "amount": amount,
        "frequency": frequency,
        "start_on": start_on.isoformat(),
        "note": "Rent",
    }
    response = client.post("/scheduled-transfers", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _run(now: date = TODAY) -> schedules.RunSummary:
    with db.get_sessionmaker()() as session:
        return schedules.run_due(session, now)


def _balance(client: TestClient, headers: Headers, wallet_id: int) -> int:
    return int(client.get(f"/wallets/{wallet_id}", headers=headers).json()["balance"])


def _sql(query: str) -> int:
    with db.get_engine().connect() as connection:
        return int(connection.execute(text(query)).scalar_one())


def test_a_monthly_transfer_is_paid_on_its_date_then_moves_to_next_month(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 100_000), _open(client, sara)
    plan = _plan(client, ali, alis, saras, start_on=TODAY + timedelta(days=1))

    early = _run()  # not due yet
    on_the_day = _run(TODAY + timedelta(days=1))
    listed = client.get("/scheduled-transfers", headers=ali).json()[0]

    assert (early.paid, on_the_day.paid) == (0, 1)
    assert _balance(client, sara, saras) == 10_000
    assert listed["id"] == plan["id"]
    assert listed["runs"][0]["status"] == "paid"
    assert listed["next_run_on"] > (TODAY + timedelta(days=1)).isoformat()


def test_running_the_worker_twice_pays_once(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 100_000), _open(client, sara)
    _plan(client, ali, alis, saras)

    first, second = _run(), _run()

    assert (first.paid, second.paid) == (1, 0)
    assert _balance(client, sara, saras) == 10_000


def test_workers_running_at_the_same_moment_pay_each_schedule_once(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 1_000_000), _open(client, sara)
    for _ in range(10):
        _plan(client, ali, alis, saras, amount=1_000)
    barrier = threading.Barrier(4)
    paid: list[int] = []

    def worker() -> None:
        barrier.wait()  # four workers start their pass at the same instant
        paid.append(_run().paid)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # SKIP LOCKED shares the 10 schedules out; the unique run row backs it up.
    assert sum(paid) == 10
    assert _balance(client, sara, saras) == 10_000
    assert _sql("SELECT count(*) FROM scheduled_runs") == 10
    assert _sql("SELECT coalesce(sum(amount), 0) FROM ledger_entries") == 0


def test_a_payment_that_fails_is_recorded_and_the_schedule_carries_on(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 5_000), _open(client, sara)  # 50 MAD, rent is 100
    _plan(client, ali, alis, saras, frequency="weekly")

    summary = _run()
    listed = client.get("/scheduled-transfers", headers=ali).json()[0]

    assert (summary.paid, summary.failed) == (0, 1)
    assert listed["status"] == "active"
    assert listed["runs"][0] == {
        "run_on": TODAY.isoformat(),
        "status": "failed",
        "transfer_id": None,
        "error": "insufficient_funds",
    }
    assert listed["next_run_on"] == (TODAY + timedelta(days=7)).isoformat()
    assert _balance(client, ali, alis) == 5_000


def test_a_one_off_completes_and_a_cancelled_schedule_pays_nothing(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _open(client, ali, 100_000), _open(client, sara)
    once = _plan(client, ali, alis, saras, frequency="once")
    cancelled = _plan(client, ali, alis, saras, amount=20_000)
    client.post(f"/scheduled-transfers/{cancelled['id']}/cancel", headers=ali)

    _run()
    by_id = {s["id"]: s for s in client.get("/scheduled-transfers", headers=ali).json()}

    assert by_id[once["id"]]["status"] == "completed"
    assert by_id[once["id"]]["next_run_on"] is None
    assert by_id[cancelled["id"]]["status"] == "cancelled"
    assert by_id[cancelled["id"]]["runs"] == []
    assert _balance(client, sara, saras) == 10_000


def test_only_the_owner_sees_or_cancels_a_schedule(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, eve = make_user("ali@example.com"), make_user("eve@example.com")
    alis, eves = _open(client, ali, 100_000), _open(client, eve)
    plan = _plan(client, ali, alis, eves)

    stolen = {
        "from_wallet_id": alis,
        "to_wallet_id": eves,
        "amount": 100_000,
        "frequency": "once",
        "start_on": TODAY.isoformat(),
    }

    assert client.get("/scheduled-transfers", headers=eve).json() == []
    assert client.post(f"/scheduled-transfers/{plan['id']}/cancel", headers=eve).status_code == 404
    # Eve can't plan payments out of Ali's account either.
    response = client.post("/scheduled-transfers", json=stolen, headers=eve)
    assert response.json()["error"]["code"] == "wallet_not_found"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"start_on": (TODAY - timedelta(days=1)).isoformat()}, "start_in_past"),
        ({"to_wallet_id": 999_999}, "invalid_recipient"),
        ({"frequency": "daily"}, "validation_error"),
        ({"amount": 0}, "validation_error"),
    ],
)
def test_refuses_bad_plans(
    client: TestClient, make_user: Callable[[str], Headers], change: dict[str, object], code: str
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    body = {
        "from_wallet_id": _open(client, ali),
        "to_wallet_id": _open(client, sara),
        "amount": 10_000,
        "frequency": "monthly",
        "start_on": TODAY.isoformat(),
        **change,
    }

    response = client.post("/scheduled-transfers", json=body, headers=ali)

    assert response.json()["error"]["code"] == code


def test_the_worker_command_runs_one_pass(
    client: TestClient, make_user: Callable[[str], Headers], capsys: pytest.CaptureFixture[str]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    _plan(client, ali, _open(client, ali, 100_000), _open(client, sara))

    assert cli(["run-scheduled"]) == 0
    assert "1 paid, 0 failed" in capsys.readouterr().out
