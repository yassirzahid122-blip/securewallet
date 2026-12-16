"""Refresh token rotation, reuse detection, logout and password change."""

import threading
from collections import Counter
from collections.abc import Callable
from datetime import datetime

import httpx
import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.security import totp
from app.security.tokens import decode_access_token, hash_refresh_token
from tests.integration.conftest import PASSWORD

EMAIL = "ali@example.com"
Tokens = dict[str, str]


@pytest.fixture
def login(client: TestClient) -> Callable[[], Tokens]:
    """Register Ali once; each call is a new login (a new device) returning its tokens."""
    assert (
        client.post("/auth/register", json={"email": EMAIL, "password": PASSWORD}).status_code
        == 201
    )

    def new_login() -> Tokens:
        body: Tokens = client.post(
            "/auth/login", data={"username": EMAIL, "password": PASSWORD}
        ).json()
        return body

    return new_login


def _bearer(tokens: Tokens) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def _refresh(client: TestClient, refresh_token: str) -> httpx.Response:
    return client.post("/auth/refresh", json={"refresh_token": refresh_token})


def _expiry(refresh_token: str) -> datetime:
    with db.get_engine().connect() as connection:
        value = connection.scalar(
            text("SELECT expires_at FROM refresh_tokens WHERE token_hash = :h"),
            {"h": hash_refresh_token(refresh_token)},
        )
    assert isinstance(value, datetime)
    return value


def test_refresh_rotates_the_refresh_token(client: TestClient, login: Callable[[], Tokens]) -> None:
    first = login()

    response = _refresh(client, first["refresh_token"])

    assert response.status_code == 200
    second = response.json()
    assert second["refresh_token"] != first["refresh_token"]
    assert client.get("/auth/me", headers=_bearer(second)).status_code == 200
    # Same deadline as the original login: refreshing can't extend a session.
    assert _expiry(second["refresh_token"]) == _expiry(first["refresh_token"])


def test_reusing_a_rotated_token_ends_every_session(
    client: TestClient, login: Callable[[], Tokens]
) -> None:
    stolen = login()
    real_user = _refresh(client, stolen["refresh_token"]).json()  # the real user refreshes
    other_device = login()

    attacker = _refresh(client, stolen["refresh_token"])  # the thief replays the old copy

    assert attacker.status_code == 401
    # Everything of this user is now dead: the newest refresh token...
    assert _refresh(client, real_user["refresh_token"]).status_code == 401
    assert _refresh(client, other_device["refresh_token"]).status_code == 401
    # ...and the access tokens too, through the bumped token version.
    assert client.get("/auth/me", headers=_bearer(real_user)).status_code == 401
    assert client.get("/auth/me", headers=_bearer(other_device)).status_code == 401
    # Logging in again works.
    assert client.get("/auth/me", headers=_bearer(login())).status_code == 200


def test_same_refresh_token_sent_10_times_at_once_rotates_once(
    live_server: str, login: Callable[[], Tokens]
) -> None:
    refresh_token = login()["refresh_token"]
    barrier = threading.Barrier(10)
    statuses: list[int] = []

    with httpx.Client(base_url=live_server, timeout=30) as http:

        def send() -> None:
            barrier.wait()
            response = http.post("/auth/refresh", json={"refresh_token": refresh_token})
            statuses.append(response.status_code)

        threads = [threading.Thread(target=send) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    assert Counter(statuses) == {200: 1, 401: 9}


def test_logout_revokes_this_device_only(client: TestClient, login: Callable[[], Tokens]) -> None:
    phone, laptop = login(), login()

    response = client.post(
        "/auth/logout", json={"refresh_token": phone["refresh_token"]}, headers=_bearer(phone)
    )

    assert response.status_code == 204
    assert _refresh(client, phone["refresh_token"]).status_code == 401
    assert _refresh(client, laptop["refresh_token"]).status_code == 200


def test_logout_everywhere(client: TestClient, login: Callable[[], Tokens]) -> None:
    phone, laptop = login(), login()

    client.post("/auth/logout", json={"all_devices": True}, headers=_bearer(phone))

    assert _refresh(client, laptop["refresh_token"]).status_code == 401
    assert client.get("/auth/me", headers=_bearer(laptop)).status_code == 401


def test_nobody_can_revoke_someone_elses_token(
    client: TestClient, login: Callable[[], Tokens], make_user: Callable[[str], dict[str, str]]
) -> None:
    alis = login()
    sara = make_user("sara@example.com")

    client.post("/auth/logout", json={"refresh_token": alis["refresh_token"]}, headers=sara)

    assert _refresh(client, alis["refresh_token"]).status_code == 200


def test_password_change_ends_every_session(
    client: TestClient, login: Callable[[], Tokens]
) -> None:
    phone, laptop = login(), login()
    new_password = "a-brand-new-long-password"

    wrong = client.post(
        "/auth/password",
        json={"current_password": "not-it", "new_password": new_password},
        headers=_bearer(phone),
    )
    right = client.post(
        "/auth/password",
        json={"current_password": PASSWORD, "new_password": new_password},
        headers=_bearer(phone),
    )

    assert wrong.status_code == 401
    assert right.status_code == 204
    for device in (phone, laptop):
        assert client.get("/auth/me", headers=_bearer(device)).status_code == 401
        assert _refresh(client, device["refresh_token"]).status_code == 401
    old = client.post("/auth/login", data={"username": EMAIL, "password": PASSWORD})
    new = client.post("/auth/login", data={"username": EMAIL, "password": new_password})
    assert old.status_code == 401
    assert new.status_code == 200


def test_password_change_with_2fa_needs_a_code(
    client: TestClient, login: Callable[[], Tokens], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_800_000_000.0
    monkeypatch.setattr(totp, "current_time", lambda: now)
    headers = _bearer(login())
    secret = client.post("/auth/2fa/setup", headers=headers).json()["secret"]
    client.post("/auth/2fa/enable", json={"code": pyotp.TOTP(secret).at(now)}, headers=headers)
    now += 30
    body = {"current_password": PASSWORD, "new_password": "a-brand-new-long-password"}

    no_code = client.post("/auth/password", json=body, headers=headers)
    with_code = client.post(
        "/auth/password", json={**body, "code": pyotp.TOTP(secret).at(now)}, headers=headers
    )

    assert no_code.json()["error"]["code"] == "two_factor_code_required"
    assert with_code.status_code == 204


def test_refreshed_tokens_keep_the_two_factor_mark(
    client: TestClient, login: Callable[[], Tokens], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_800_000_000.0
    monkeypatch.setattr(totp, "current_time", lambda: now)
    headers = _bearer(login())
    secret = client.post("/auth/2fa/setup", headers=headers).json()["secret"]
    client.post("/auth/2fa/enable", json={"code": pyotp.TOTP(secret).at(now)}, headers=headers)
    now += 30
    mfa_token = client.post("/auth/login", data={"username": EMAIL, "password": PASSWORD}).json()[
        "mfa_token"
    ]
    tokens = client.post(
        "/auth/login/2fa", json={"mfa_token": mfa_token, "code": pyotp.TOTP(secret).at(now)}
    ).json()

    refreshed = _refresh(client, tokens["refresh_token"]).json()

    assert decode_access_token(refreshed["access_token"]).used_two_factor
