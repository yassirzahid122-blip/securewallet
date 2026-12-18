import threading
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db
from app.security import totp
from app.security.tokens import create_mfa_token, decode_access_token
from tests.integration.conftest import PASSWORD

Headers = dict[str, str]
LARGE = 500_000  # 5,000.00 MAD, the default threshold


class Clock:
    """Replaces the server's clock for code checks, so each step can use a fresh code."""

    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def tick(self) -> None:
        self.now += 30  # the next code window


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(totp, "current_time", lambda: fake.now)
    return fake


def _code(secret: str, clock: Clock) -> str:
    return pyotp.TOTP(secret).at(clock.now)


def _login(client: TestClient, email: str) -> httpx.Response:
    return client.post("/auth/login", data={"username": email, "password": PASSWORD})


def _turn_on(client: TestClient, headers: Headers, clock: Clock) -> str:
    """Set up and enable 2FA; return the secret."""
    secret: str = client.post("/auth/2fa/setup", headers=headers).json()["secret"]
    assert (
        client.post(
            "/auth/2fa/enable", json={"code": _code(secret, clock)}, headers=headers
        ).status_code
        == 204
    )
    clock.tick()
    return secret


def test_setup_gives_a_secret_and_qr_code_but_does_not_turn_2fa_on(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali = make_user("ali@example.com")

    response = client.post("/auth/2fa/setup", headers=ali)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert len(body["secret"]) == 32
    assert body["otpauth_uri"].startswith(
        "otpauth://totp/Atlas%20Savings%20%26%20Trust:ali%40example.com?"
    )
    assert body["qr_code_svg"].startswith("<svg")
    # Not on until a first code proves the app has the secret.
    assert client.get("/auth/me", headers=ali).json()["two_factor_enabled"] is False
    assert "access_token" in _login(client, "ali@example.com").json()


def test_secret_is_encrypted_in_the_database(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    secret = client.post("/auth/2fa/setup", headers=make_user("ali@example.com")).json()["secret"]

    with db.get_engine().connect() as connection:
        stored = connection.scalar(text("SELECT totp_secret FROM users"))

    assert stored is not None and secret not in stored
    assert totp.decrypt_secret(stored) == secret


def test_enabling_needs_setup_first_and_a_valid_code(
    client: TestClient, make_user: Callable[[str], Headers], clock: Clock
) -> None:
    ali = make_user("ali@example.com")

    not_started = client.post("/auth/2fa/enable", json={"code": "123456"}, headers=ali)
    secret = client.post("/auth/2fa/setup", headers=ali).json()["secret"]
    wrong = client.post("/auth/2fa/enable", json={"code": "000000"}, headers=ali)
    right = client.post("/auth/2fa/enable", json={"code": _code(secret, clock)}, headers=ali)
    again = client.post("/auth/2fa/setup", headers=ali)

    assert not_started.json()["error"]["code"] == "two_factor_not_started"
    assert wrong.status_code == 401
    assert right.status_code == 204
    assert client.get("/auth/me", headers=ali).json()["two_factor_enabled"] is True
    assert again.json()["error"]["code"] == "two_factor_already_enabled"


def test_login_needs_the_password_then_a_code(
    client: TestClient, make_user: Callable[[str], Headers], clock: Clock
) -> None:
    secret = _turn_on(client, make_user("ali@example.com"), clock)

    challenge = _login(client, "ali@example.com").json()
    assert challenge["two_factor_required"] is True
    assert "access_token" not in challenge
    # The MFA token is not an access token.
    as_bearer = {"Authorization": f"Bearer {challenge['mfa_token']}"}
    assert client.get("/auth/me", headers=as_bearer).status_code == 401

    wrong = client.post(
        "/auth/login/2fa", json={"mfa_token": challenge["mfa_token"], "code": "000000"}
    )
    code = _code(secret, clock)
    right = client.post("/auth/login/2fa", json={"mfa_token": challenge["mfa_token"], "code": code})

    assert wrong.status_code == 401
    assert right.status_code == 200
    tokens = right.json()
    assert decode_access_token(tokens["access_token"]).used_two_factor
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.json()["email"] == "ali@example.com"


def test_a_code_works_only_once(
    client: TestClient, make_user: Callable[[str], Headers], clock: Clock
) -> None:
    secret = _turn_on(client, make_user("ali@example.com"), clock)
    mfa_token = _login(client, "ali@example.com").json()["mfa_token"]
    code = _code(secret, clock)

    first = client.post("/auth/login/2fa", json={"mfa_token": mfa_token, "code": code})
    replayed = client.post("/auth/login/2fa", json={"mfa_token": mfa_token, "code": code})
    clock.tick()
    next_code = client.post(
        "/auth/login/2fa", json={"mfa_token": mfa_token, "code": _code(secret, clock)}
    )

    assert first.status_code == 200
    assert replayed.status_code == 401
    assert next_code.status_code == 200


def test_expired_mfa_token_is_refused(
    client: TestClient, make_user: Callable[[str], Headers], clock: Clock
) -> None:
    secret = _turn_on(client, make_user("ali@example.com"), clock)
    expired = create_mfa_token(_ali_id(), now=datetime.now(UTC) - timedelta(minutes=6))

    response = client.post(
        "/auth/login/2fa", json={"mfa_token": expired, "code": _code(secret, clock)}
    )

    assert response.status_code == 401


def _ali_id() -> int:
    with db.get_engine().connect() as connection:
        user_id = connection.scalar(text("SELECT id FROM users WHERE email = 'ali@example.com'"))
    assert isinstance(user_id, int)
    return user_id


def test_same_code_sent_10_times_at_once_logs_in_once(
    live_server: str, client: TestClient, make_user: Callable[[str], Headers], clock: Clock
) -> None:
    secret = _turn_on(client, make_user("ali@example.com"), clock)
    mfa_token = _login(client, "ali@example.com").json()["mfa_token"]
    body = {"mfa_token": mfa_token, "code": _code(secret, clock)}
    barrier = threading.Barrier(10)
    statuses: list[int] = []

    with httpx.Client(base_url=live_server, timeout=30) as http:

        def send() -> None:
            barrier.wait()
            statuses.append(http.post("/auth/login/2fa", json=body).status_code)

        threads = [threading.Thread(target=send) for _ in range(10)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

    # The user row lock makes the checks run one by one: the first spends the code.
    assert Counter(statuses) == {200: 1, 401: 9}


def _wallet_with(client: TestClient, headers: Headers, centimes: int) -> int:
    wallet_id: int = client.post("/wallets", json={"currency": "MAD"}, headers=headers).json()["id"]
    if centimes:
        client.post(f"/wallets/{wallet_id}/deposits", json={"amount": centimes}, headers=headers)
    return wallet_id


def test_large_transfers_need_2fa_on(
    client: TestClient, make_user: Callable[[str], Headers]
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    alis, saras = _wallet_with(client, ali, 2 * LARGE), _wallet_with(client, sara, 0)

    def send(amount: int) -> httpx.Response:
        return client.post(
            "/transfers",
            json={"from_wallet_id": alis, "to_wallet_id": saras, "amount": amount},
            headers=ali,
        )

    large, just_under = send(LARGE), send(LARGE - 1)

    assert large.status_code == 403
    assert large.json()["error"]["code"] == "two_factor_setup_required"
    assert "5,000.00 MAD" in large.json()["error"]["message"]
    assert just_under.status_code == 201


def test_large_transfers_need_a_fresh_code(
    client: TestClient, make_user: Callable[[str], Headers], clock: Clock
) -> None:
    ali, sara = make_user("ali@example.com"), make_user("sara@example.com")
    secret = _turn_on(client, ali, clock)
    alis, saras = _wallet_with(client, ali, 3 * LARGE), _wallet_with(client, sara, 0)
    body = {"from_wallet_id": alis, "to_wallet_id": saras, "amount": LARGE}

    def send(code: str | None, key: str) -> httpx.Response:
        headers = {**ali, "Idempotency-Key": key}
        if code is not None:
            headers["X-TOTP-Code"] = code
        return client.post("/transfers", json=body, headers=headers)

    code = _code(secret, clock)
    no_code = send(None, "k1")
    wrong = send("000000", "k2")
    ok = send(code, "k3")
    retry = send(code, "k3")  # same key: a replay of the saved answer, not a new transfer
    reused = send(code, "k4")  # a new transfer with a spent code

    assert no_code.json()["error"]["code"] == "two_factor_code_required"
    assert wrong.json()["error"]["code"] == "invalid_two_factor_code"
    assert ok.status_code == 201
    assert retry.status_code == 201 and retry.headers["Idempotent-Replayed"] == "true"
    assert retry.json()["id"] == ok.json()["id"]
    assert reused.json()["error"]["code"] == "invalid_two_factor_code"
    balance = client.get(f"/wallets/{saras}", headers=sara).json()["balance"]
    assert balance == LARGE  # exactly one large transfer went through


def test_turning_2fa_off_needs_the_password_and_a_code(
    client: TestClient, make_user: Callable[[str], Headers], clock: Clock
) -> None:
    ali = make_user("ali@example.com")
    secret = _turn_on(client, ali, clock)

    wrong_password = client.post(
        "/auth/2fa/disable",
        json={"password": "not-the-password", "code": _code(secret, clock)},
        headers=ali,
    )
    right = client.post(
        "/auth/2fa/disable", json={"password": PASSWORD, "code": _code(secret, clock)}, headers=ali
    )

    assert wrong_password.status_code == 401
    assert right.status_code == 204
    assert "access_token" in _login(client, "ali@example.com").json()
