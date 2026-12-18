"""The demo seed: real data through the services, safe to rerun, never in production."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.cli import main as cli
from app.config import get_settings
from app.services import demo


@pytest.fixture
def production(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("APP_ENV", "production")
    get_settings.cache_clear()
    yield
    monkeypatch.undo()
    get_settings.cache_clear()


def login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post("/auth/login", data={"username": email, "password": demo.DEMO_PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_demo_users_have_names_and_three_months_of_history(client: TestClient) -> None:
    assert cli(["seed-demo"]) == 0

    ali = login(client, demo.ALI)
    assert client.get("/auth/me", headers=ali).json()["full_name"] == "Ali Alaoui"
    wallet, savings = client.get("/wallets", headers=ali).json()
    assert (wallet["account_type"], wallet["nickname"]) == ("checking", "Everyday")
    assert (savings["account_type"], savings["nickname"]) == ("savings", "Emergency fund")
    assert wallet["balance"] > 0
    assert savings["balance"] == 3 * 200_000  # three monthly savings
    # Opened before its history starts, not on the day the seed ran.
    opened = datetime.fromisoformat(wallet["created_at"])
    assert opened < datetime.now(UTC) - timedelta(days=demo.DAYS)
    [check] = client.get("/checks", headers=ali).json()
    assert (check["status"], check["amount"]) == ("pending", 125_000)
    history = client.get(f"/wallets/{wallet['id']}/history?limit=100", headers=ali).json()
    assert len(history) > 50  # more than the web app's first page

    # Each payment has a note, and transfers name the other person.
    assert all(item["note"] for item in history)
    transfers = [item for item in history if item["kind"] != "deposit"]
    assert {item["counterparty_name"] for item in transfers} <= {
        "Ali A.",  # his own savings account
        "Sara B.",
        "Youssef A.",
        "Imane I.",
        "Karim T.",
    }

    # Spread over the three months, and nothing is dated in the future.
    dates = [datetime.fromisoformat(item["created_at"]) for item in history]
    assert max(dates) <= datetime.now(UTC)
    assert max(dates) - min(dates) > timedelta(days=80)


def test_the_ledger_still_balances_after_seeding() -> None:
    assert cli(["seed-demo"]) == 0

    with db.get_engine().connect() as connection:
        total = connection.scalar(text("SELECT sum(amount) FROM ledger_entries"))
        lopsided = connection.scalar(
            text(
                "SELECT count(*) FROM (SELECT transfer_id FROM ledger_entries"
                " GROUP BY transfer_id HAVING sum(amount) <> 0 OR count(*) <> 2) t"
            )
        )
        negative = connection.scalar(
            text(
                "SELECT count(*) FROM (SELECT w.id FROM wallets w JOIN ledger_entries e"
                " ON e.wallet_id = w.id WHERE w.kind = 'user'"
                " GROUP BY w.id HAVING sum(e.amount) < 0) t"
            )
        )
    assert total == 0
    assert lopsided == 0
    assert negative == 0


def test_the_plan_is_the_same_every_time_and_all_in_the_past() -> None:
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)

    first, second = demo.plan(now), demo.plan(now)

    assert first == second
    assert all(now - timedelta(days=demo.DAYS + 1) < p.at < now for p in first)
    assert [p.at for p in first] == sorted(p.at for p in first)


def test_running_it_twice_changes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["seed-demo"]) == 0
    first = capsys.readouterr().out
    assert cli(["seed-demo"]) == 0
    second = capsys.readouterr().out

    assert "already exist" in second
    # Same wallets and balances both times.
    assert first.splitlines()[1:11] == second.splitlines()[1:11]


@pytest.mark.usefixtures("production")
def test_it_refuses_to_run_in_production(client: TestClient) -> None:
    assert cli(["seed-demo"]) == 1
    response = client.post(
        "/auth/login", data={"username": demo.ALI, "password": demo.DEMO_PASSWORD}
    )
    assert response.status_code == 401
