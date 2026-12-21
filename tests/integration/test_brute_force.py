"""Phase 3 "Done when": a brute-force login is locked. Plus the Redis rate limits."""

from collections.abc import Callable

import httpx
import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.config import get_settings
from app.security import rate_limit, totp
from tests.integration.conftest import PASSWORD

Headers = dict[str, str]
EMAIL = "ali@example.com"


@pytest.fixture
def no_ip_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    """For the lockout tests, which make more logins than the per-IP rate limit allows."""
    monkeypatch.setattr(get_settings(), "login_attempts_per_minute", 1000)


def _login(client: TestClient, password: str, email: str = EMAIL) -> httpx.Response:
    return client.post("/auth/login", data={"username": email, "password": password})


def _end_lock_now() -> None:
    """Stand-in for waiting 15 minutes."""
    with db.get_engine().begin() as connection:
        connection.execute(text("UPDATE users SET locked_until = now() - interval '1 second'"))


def _failed_logins() -> int:
    with db.get_engine().connect() as connection:
        count = connection.scalar(
            text("SELECT failed_logins FROM users WHERE email = :e"), {"e": EMAIL}
        )
    assert isinstance(count, int)
    return count


def test_five_wrong_passwords_lock_the_account(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    make_user(EMAIL)

    wrong = [_login(client, f"guess-number-{i}").status_code for i in range(5)]
    right_while_locked = _login(client, PASSWORD)

    assert wrong == [401] * 5
    # Locked: even the right password is refused...
    assert right_while_locked.status_code == 401
    # ...with the very same answer as a wrong password, so the lock reveals nothing.
    assert right_while_locked.json()["error"]["code"] == "invalid_credentials"
    assert right_while_locked.json()["error"]["message"] == "Incorrect email or password"

    _end_lock_now()
    assert _login(client, PASSWORD).status_code == 200


def test_a_successful_login_resets_the_count(
    client: TestClient, make_user: Callable[[str], Headers], no_ip_limit: None
) -> None:
    make_user(EMAIL)

    for i in range(4):
        _login(client, f"guess-number-{i}")
    assert _failed_logins() == 4
    assert _login(client, PASSWORD).status_code == 200
    assert _failed_logins() == 0
    for i in range(4):  # 4 more wrong ones are not 8 in a row
        _login(client, f"guess-number-{i}")

    assert _login(client, PASSWORD).status_code == 200


def test_wrong_2fa_codes_lock_the_account_too(
    client: TestClient,
    make_user: Callable[[str], Headers],
    monkeypatch: pytest.MonkeyPatch,
    no_ip_limit: None,
) -> None:
    now = 1_800_000_000.0
    monkeypatch.setattr(totp, "current_time", lambda: now)
    headers = make_user(EMAIL)
    secret = client.post("/auth/2fa/setup", headers=headers).json()["secret"]
    client.post("/auth/2fa/enable", json={"code": pyotp.TOTP(secret).at(now)}, headers=headers)
    now += 30

    def mfa_token() -> str:
        token: str = _login(client, PASSWORD).json()["mfa_token"]
        return token

    # Logging in again with the password between guesses must not reset the count.
    for _ in range(5):
        token = mfa_token()
        client.post("/auth/login/2fa", json={"mfa_token": token, "code": "000000"})
    right_code = client.post(
        "/auth/login/2fa", json={"mfa_token": token, "code": pyotp.TOTP(secret).at(now)}
    )

    assert right_code.status_code == 401  # locked, even with the right code
    assert _login(client, PASSWORD).status_code == 401  # and the password step too


def test_login_attempts_are_rate_limited_per_ip(
    client: TestClient, make_user: Callable[[str], Headers], frozen_minute: None
) -> None:
    make_user(EMAIL)  # 1 login
    limit = get_settings().login_attempts_per_minute

    # Spread over several emails, as in credential stuffing: the lockout alone wouldn't
    # see it, because no single account gets 5 failures.
    statuses = [
        _login(client, "wrong-password", email=f"user{i}@example.com").status_code
        for i in range(limit)
    ]

    assert statuses[: limit - 1] == [401] * (limit - 1)
    assert statuses[-1] == 429
    blocked = _login(client, PASSWORD)
    assert blocked.status_code == 429  # even the right password, until the minute ends
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert 0 < int(blocked.headers["Retry-After"]) <= 60


def test_registrations_are_rate_limited_per_ip(client: TestClient, frozen_minute: None) -> None:
    limit = get_settings().registrations_per_minute

    statuses = [
        client.post(
            "/auth/register", json={"email": f"bot{i}@example.com", "password": PASSWORD}
        ).status_code
        for i in range(limit + 1)
    ]

    assert statuses == [201] * limit + [429]


def test_transfers_are_rate_limited_per_user(
    client: TestClient,
    make_user: Callable[[str], Headers],
    monkeypatch: pytest.MonkeyPatch,
    frozen_minute: None,
) -> None:
    monkeypatch.setattr(get_settings(), "transfers_per_minute", 3)
    ali, sara = make_user(EMAIL), make_user("sara@example.com")
    alis = client.post("/wallets", json={"currency": "MAD"}, headers=ali).json()["id"]
    saras = client.post("/wallets", json={"currency": "MAD"}, headers=sara).json()["id"]
    client.post(f"/wallets/{alis}/deposits", json={"amount": 1_000}, headers=ali)
    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": 1}

    statuses = [client.post("/transfers", json=body, headers=ali).status_code for _ in range(4)]
    saras_own = client.post(
        "/transfers", json={**body, "from_wallet_id": saras, "to_wallet_id": alis}, headers=sara
    )

    assert statuses == [201, 201, 201, 429]
    assert saras_own.status_code == 201  # Ali's limit doesn't touch Sara's


def test_rate_limit_lets_requests_through_when_redis_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1/0")  # nothing there
    rate_limit.get_redis.cache_clear()
    try:
        decision = rate_limit.hit("anything", limit=1)
    finally:
        rate_limit.get_redis.cache_clear()

    assert decision.allowed  # fail open; the PostgreSQL lockout still guards passwords
