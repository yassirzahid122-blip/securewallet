"""The demo seed: real data through the services, safe to rerun, never in production."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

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


def test_demo_users_can_log_in_and_see_their_money(client: TestClient) -> None:
    assert cli(["seed-demo"]) == 0

    ali = login(client, demo.ALI)
    [wallet] = client.get("/wallets", headers=ali).json()
    # 5,000.00 deposited, 120.00 and 300.00 sent, 45.50 received.
    assert wallet["balance"] == 500_000 - 12_000 + 4_550 - 30_000
    history = client.get(f"/wallets/{wallet['id']}/history", headers=ali).json()
    assert len(history) == 4  # the deposit and the three transfers

    sara = login(client, demo.SARA)
    [wallet] = client.get("/wallets", headers=sara).json()
    assert wallet["balance"] == 100_000 + 12_000 - 4_550 + 30_000


def test_running_it_twice_changes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(["seed-demo"]) == 0
    first = capsys.readouterr().out
    assert cli(["seed-demo"]) == 0
    second = capsys.readouterr().out

    assert "already exist" in second
    # Same wallets and balances both times.
    assert first.splitlines()[1:3] == second.splitlines()[1:3]


@pytest.mark.usefixtures("production")
def test_it_refuses_to_run_in_production(client: TestClient) -> None:
    assert cli(["seed-demo"]) == 1
    response = client.post(
        "/auth/login", data={"username": demo.ALI, "password": demo.DEMO_PASSWORD}
    )
    assert response.status_code == 401
