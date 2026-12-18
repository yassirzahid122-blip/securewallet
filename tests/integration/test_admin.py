"""Admin routes: role checks, alert review and wallet freezing."""

from collections.abc import Callable
from typing import Any

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.cli import main as cli
from app.security import totp
from tests.integration.conftest import PASSWORD

Headers = dict[str, str]
ADMIN = "admin@example.com"


class Clock:
    now = 1_800_000_000.0


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(totp, "current_time", lambda: fake.now)
    return fake


def _two_factor_login(client: TestClient, email: str, clock: Clock) -> Headers:
    """Turn 2FA on for a registered user, then log in with password + code."""
    headers = _password_login(client, email)
    secret = client.post("/auth/2fa/setup", headers=headers).json()["secret"]
    client.post(
        "/auth/2fa/enable", json={"code": pyotp.TOTP(secret).at(clock.now)}, headers=headers
    )
    clock.now += 30
    mfa_token = client.post("/auth/login", data={"username": email, "password": PASSWORD}).json()[
        "mfa_token"
    ]
    tokens = client.post(
        "/auth/login/2fa", json={"mfa_token": mfa_token, "code": pyotp.TOTP(secret).at(clock.now)}
    ).json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _password_login(client: TestClient, email: str) -> Headers:
    token = client.post("/auth/login", data={"username": email, "password": PASSWORD}).json()
    return {"Authorization": f"Bearer {token['access_token']}"}


@pytest.fixture
def admin(client: TestClient, make_user: Callable[[str], Headers], clock: Clock) -> Headers:
    make_user(ADMIN)
    assert cli(["make-admin", ADMIN]) == 0
    return _two_factor_login(client, ADMIN, clock)


@pytest.fixture
def burst(client: TestClient, make_user: Callable[[str], Headers]) -> dict[str, Any]:
    """Ali sends 6 transfers in a minute: one velocity alert."""
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis = client.post("/wallets", json={"currency": "MAD"}, headers=ali).json()["id"]
    saras = client.post("/wallets", json={"currency": "MAD"}, headers=sara).json()["id"]
    client.post(f"/wallets/{alis}/deposits", json={"amount": 10_000}, headers=ali)
    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 100}
    for _ in range(6):
        assert client.post("/transfers", json=body, headers=ali).status_code == 201
    return {"ali": ali, "alis": alis, "saras": saras, "body": body}


ADMIN_ROUTES = [
    ("GET", "/admin/alerts"),
    ("POST", "/admin/alerts/1/review"),
    ("POST", "/admin/wallets/1/freeze"),
    ("POST", "/admin/wallets/1/unfreeze"),
    ("GET", "/admin/audit"),
]


@pytest.mark.parametrize(("method", "path"), ADMIN_ROUTES)
def test_ordinary_users_get_403_on_every_admin_route(
    client: TestClient, make_user: Callable[[str], Headers], method: str, path: str
) -> None:
    ali = make_user("ali@example.com")

    response = client.request(method, path, headers=ali, json={"resolution": "dismissed"})
    anonymous = client.request(method, path, json={"resolution": "dismissed"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert anonymous.status_code == 401


def test_an_admin_must_have_logged_in_with_2fa(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    make_user(ADMIN)
    cli(["make-admin", ADMIN])

    response = client.get("/admin/alerts", headers=_password_login(client, ADMIN))

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "two_factor_login_required"


def test_admin_reviews_an_alert_and_freezes_the_wallet(
    client: TestClient, admin: Headers, burst: dict[str, Any]
) -> None:
    alerts = client.get("/admin/alerts", headers=admin).json()
    assert [(a["rule"], a["user_email"], a["wallet_id"]) for a in alerts] == [
        ("velocity", "ali@example.com", burst["alis"])
    ]

    review = client.post(
        f"/admin/alerts/{alerts[0]['id']}/review",
        json={"resolution": "confirmed", "freeze_wallet": True},
        headers=admin,
    )
    again = client.post(
        f"/admin/alerts/{alerts[0]['id']}/review", json={"resolution": "dismissed"}, headers=admin
    )

    assert review.status_code == 200
    assert review.json()["resolution"] == "confirmed"
    assert again.json()["error"]["code"] == "alert_already_reviewed"
    assert client.get("/admin/alerts", headers=admin).json() == []  # nothing open now
    # The wallet is frozen: no money out, no money in.
    ali = burst["ali"]
    transfer = client.post("/transfers", json=burst["body"], headers=ali)
    deposit = client.post(f"/wallets/{burst['alis']}/deposits", json={"amount": 1}, headers=ali)
    assert transfer.json()["error"]["code"] == "wallet_not_active"
    assert deposit.json()["error"]["code"] == "wallet_not_active"
    assert client.get(f"/wallets/{burst['alis']}", headers=ali).json()["status"] == "frozen"


def test_unfreezing_lets_money_move_again(
    client: TestClient, admin: Headers, burst: dict[str, Any]
) -> None:
    alis = burst["alis"]

    frozen = client.post(f"/admin/wallets/{alis}/freeze", headers=admin)
    refused = client.post("/transfers", json=burst["body"], headers=burst["ali"])
    active = client.post(f"/admin/wallets/{alis}/unfreeze", headers=admin)
    allowed = client.post("/transfers", json=burst["body"], headers=burst["ali"])

    assert frozen.json() == {"id": alis, "user_id": frozen.json()["user_id"], "status": "frozen"}
    assert refused.status_code == 409
    assert active.json()["status"] == "active"
    assert allowed.status_code == 201


def test_the_system_wallet_and_unknown_wallets_cannot_be_frozen(
    client: TestClient, admin: Headers
) -> None:
    with db.get_engine().connect() as connection:
        system_id = connection.scalar(text("SELECT id FROM wallets WHERE kind = 'system'"))

    assert client.post(f"/admin/wallets/{system_id}/freeze", headers=admin).status_code == 404
    assert client.post("/admin/wallets/999999/freeze", headers=admin).status_code == 404


def test_admin_actions_are_in_the_audit_log(
    client: TestClient, admin: Headers, burst: dict[str, Any]
) -> None:
    alert_id = client.get("/admin/alerts", headers=admin).json()[0]["id"]
    client.post(
        f"/admin/alerts/{alert_id}/review",
        json={"resolution": "confirmed", "freeze_wallet": True},
        headers=admin,
    )

    # The audit log is never emptied between tests: read this admin's entries only.
    me = client.get("/auth/me", headers=admin).json()
    assert me["is_admin"] is True
    admin_id = me["id"]

    def logged(action: str) -> list[dict[str, Any]]:
        params = {"action": action, "user_id": admin_id}
        entries: list[dict[str, Any]] = client.get(
            "/admin/audit", params=params, headers=admin
        ).json()
        return entries

    assert [e["details"] for e in logged("admin.wallet_frozen")] == [{"wallet_id": burst["alis"]}]
    assert logged("admin.alert_reviewed")[0]["details"]["resolution"] == "confirmed"
    assert logged("admin.granted")[0]["details"] == {"by": "command line"}


def test_make_admin_refuses_an_unknown_email() -> None:
    assert cli(["make-admin", "nobody@example.com"]) == 1
