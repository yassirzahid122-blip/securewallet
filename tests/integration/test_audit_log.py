"""The audit log records security events, and PostgreSQL keeps it insert-only."""

from collections.abc import Callable
from typing import Any

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import db
from app.config import get_settings
from app.security import totp
from tests.integration.conftest import PASSWORD

Headers = dict[str, str]
EMAIL = "ali@example.com"


def _entries(email: str = EMAIL) -> list[dict[str, Any]]:
    """The audit entries of a user, oldest first. The log is never emptied between tests,
    so it is always read for one user: user ids are never reused."""
    with db.get_engine().connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT a.action, a.ip, a.user_agent, a.request_id, a.details
                FROM audit_log a JOIN users u ON u.id = a.user_id
                WHERE u.email = :email ORDER BY a.id
                """
            ),
            {"email": email},
        ).mappings()
        return [dict(row) for row in rows]


def _actions(email: str = EMAIL) -> list[str]:
    return [entry["action"] for entry in _entries(email)]


def test_login_events_are_recorded_with_ip_agent_and_request_id(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    make_user(EMAIL)  # registers and logs in

    client.post(
        "/auth/login",
        data={"username": EMAIL, "password": "wrong-password"},
        headers={"X-Request-ID": "req-audit-1", "User-Agent": "test-browser/1.0"},
    )

    assert _actions() == ["user.registered", "login.succeeded", "login.failed"]
    failed = _entries()[-1]
    assert failed["ip"] == "testclient"
    assert failed["user_agent"] == "test-browser/1.0"
    assert failed["request_id"] == "req-audit-1"
    assert failed["details"] == {"reason": "wrong_password"}
    assert PASSWORD not in str(_entries()) and "wrong-password" not in str(_entries())


def test_unknown_email_is_recorded_without_a_user(client: TestClient) -> None:
    client.post("/auth/login", data={"username": "nobody@example.com", "password": "x"})

    with db.get_engine().connect() as connection:
        row = connection.execute(
            text(
                "SELECT user_id, details FROM audit_log WHERE action = 'login.failed' "
                "AND details->>'email' = 'nobody@example.com'"
            )
        ).one()
    assert row.user_id is None


def test_lockout_is_recorded(
    client: TestClient, make_user: Callable[[str], Headers], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "login_attempts_per_minute", 1000)
    make_user(EMAIL)

    for i in range(6):
        client.post("/auth/login", data={"username": EMAIL, "password": f"guess-{i}"})

    actions = _actions()
    assert actions.count("login.failed") == 5
    assert actions[-2:] == ["account.locked", "login.refused_locked"]


def test_money_movements_are_recorded_and_refusals_are_not(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user(EMAIL), make_user("sara@example.com")
    alis = client.post("/wallets", json={"currency": "MAD"}, headers=ali).json()["id"]
    saras = client.post("/wallets", json={"currency": "MAD"}, headers=sara).json()["id"]
    deposit = client.post(f"/wallets/{alis}/deposits", json={"amount": 1_000}, headers=ali).json()
    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 400}
    transfer = client.post("/transfers", json=body, headers=ali).json()
    client.post("/transfers", json={**body, "amount": 5_000}, headers=ali)  # refused: no funds

    entries = [e for e in _entries() if e["action"] not in ("user.registered", "login.succeeded")]
    assert [e["action"] for e in entries] == [
        "wallet.created",
        "deposit.created",
        "transfer.created",
    ]
    assert entries[1]["details"] == {
        "transfer_id": deposit["id"],
        "wallet_id": alis,
        "amount": 1_000,
    }
    assert entries[2]["details"] == {
        "transfer_id": transfer["id"],
        "from_wallet_id": alis,
        "to_wallet_id": saras,
        "amount": 400,
    }


def test_settings_changes_are_recorded(
    client: TestClient, make_user: Callable[[str], Headers], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_800_000_000.0
    monkeypatch.setattr(totp, "current_time", lambda: now)
    ali = make_user(EMAIL)
    secret = client.post("/auth/2fa/setup", headers=ali).json()["secret"]
    client.post("/auth/2fa/enable", json={"code": pyotp.TOTP(secret).at(now)}, headers=ali)
    now += 30
    client.post(
        "/auth/password",
        json={
            "current_password": PASSWORD,
            "new_password": "a-brand-new-long-password",
            "code": pyotp.TOTP(secret).at(now),
        },
        headers=ali,
    )

    assert _actions()[-3:] == ["two_factor.setup_started", "two_factor.enabled", "password.changed"]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET action = 'nothing.happened'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
def test_the_database_refuses_to_change_or_delete_entries(
    client: TestClient, make_user: Callable[[str], Headers], statement: str
) -> None:
    make_user(EMAIL)
    before = _actions()

    with pytest.raises(DBAPIError, match="audit_log is insert-only"):  # noqa: SIM117
        with db.get_engine().begin() as connection:
            connection.execute(text(statement))

    assert _actions() == before
