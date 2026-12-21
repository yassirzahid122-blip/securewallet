"""Integration tests run against a real PostgreSQL and Redis in throwaway Docker containers.

Testcontainers starts the containers once per test run, our Alembic migrations build the
schema (so the migrations are tested too), and every test starts from empty tables and
an empty Redis.
"""

import socket
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import httpx
import pyotp
import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app import db
from app.cli import main as cli
from app.config import get_settings
from app.main import app
from app.security import rate_limit, totp
from app.security.rate_limit import get_redis

ROOT = Path(__file__).resolve().parents[2]


def _clear_cached_settings() -> None:
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()
    get_redis.cache_clear()


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    with (
        PostgresContainer("postgres:17-alpine", driver="psycopg") as postgres,
        RedisContainer("redis:8-alpine") as redis_container,
    ):
        patch = pytest.MonkeyPatch()
        redis_host = redis_container.get_container_host_ip()
        redis_port = redis_container.get_exposed_port(6379)
        patch.setenv("REDIS_URL", f"redis://{redis_host}:{redis_port}/0")
        patch.setenv("POSTGRES_HOST", postgres.get_container_host_ip())
        patch.setenv("POSTGRES_PORT", str(postgres.get_exposed_port(5432)))
        patch.setenv("POSTGRES_USER", postgres.username)
        patch.setenv("POSTGRES_PASSWORD", postgres.password)
        patch.setenv("POSTGRES_DB", postgres.dbname)
        _clear_cached_settings()

        alembic_config = Config(str(ROOT / "alembic.ini"))
        alembic_config.attributes["configure_logger"] = False  # keep the app's logging
        command.upgrade(alembic_config, "head")
        yield

        db.get_engine().dispose()
        patch.undo()
        _clear_cached_settings()


@pytest.fixture(autouse=True)
def empty_tables() -> Iterator[None]:
    """After each test, remove its data but keep the system wallet the migration created.

    TRUNCATE is a table-level admin command, so the ledger's row-level insert-only
    trigger (which blocks UPDATE and DELETE) does not fire for it. The audit log refuses
    TRUNCATE as well, so it is never emptied: tests read it for their own users only.
    """
    yield
    with db.get_engine().begin() as connection:
        connection.execute(
            text(
                "TRUNCATE cards, money_requests, scheduled_runs, scheduled_transfers, payees,"
                " checks, messages, fraud_alerts, ledger_entries, transfers, refresh_tokens,"
                " idempotency_keys,"
                " user_devices"
            )
        )
        connection.execute(text("DELETE FROM wallets WHERE kind = 'user'"))
        connection.execute(text("DELETE FROM users"))
    get_redis().flushdb()  # rate-limit counters start from zero in every test


def _is_money_request(request: httpx.Request) -> bool:
    path = request.url.path
    return request.method == "POST" and (
        path == "/transfers" or path.endswith(("/deposits", "/payments"))
    )


def _add_idempotency_key(request: httpx.Request) -> None:
    if _is_money_request(request) and "Idempotency-Key" not in request.headers:
        request.headers["Idempotency-Key"] = str(uuid.uuid4())


@pytest.fixture
def client() -> TestClient:
    """A test client that gives every money request a fresh Idempotency-Key.

    Most tests are about money rules, not retries, so each deposit or transfer they make
    is a new payment. Tests about idempotency set the header themselves, and it is kept.
    """
    test_client = TestClient(app)
    test_client.event_hooks["request"].append(_add_idempotency_key)
    return test_client


@pytest.fixture(scope="session")
def live_server(database: None) -> Iterator[str]:
    """A real Uvicorn server on a free port, for tests that need truly parallel HTTP calls.

    TestClient runs requests inside the test process; this is the app as clients see it,
    with its own thread pool and connection pool, on the test database.
    """
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("test server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def bare_client() -> TestClient:
    """A test client that adds nothing, to test requests without an Idempotency-Key."""
    return TestClient(app)


PASSWORD = "a-long-test-password"


@pytest.fixture
def make_user(client: TestClient) -> Callable[[str], dict[str, str]]:
    """Register a user, log in, and return the Authorization header for them."""

    def make(email: str) -> dict[str, str]:
        assert (
            client.post("/auth/register", json={"email": email, "password": PASSWORD}).status_code
            == 201
        )
        response = client.post("/auth/login", data={"username": email, "password": PASSWORD})
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return make


Headers = dict[str, str]
ADMIN = "admin@example.com"


class Clock:
    now = 1_800_000_000.0


@pytest.fixture
def frozen_minute(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold the rate limiter's clock in the middle of one minute.

    Rate limits count per clock minute. A test that sends its requests across a minute
    boundary would see the count start again and fail now and then (it did once in CI).
    """
    monkeypatch.setattr(rate_limit, "time", SimpleNamespace(time=lambda: 1_800_000_030.0))


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(totp, "current_time", lambda: fake.now)
    return fake


def two_factor_login(client: TestClient, email: str, clock: Clock) -> Headers:
    """Turn 2FA on for a registered user, then log in with password + code."""
    headers = password_login(client, email)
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


def password_login(client: TestClient, email: str) -> Headers:
    token = client.post("/auth/login", data={"username": email, "password": PASSWORD}).json()
    return {"Authorization": f"Bearer {token['access_token']}"}


@pytest.fixture
def admin(client: TestClient, make_user: Callable[[str], Headers], clock: Clock) -> Headers:
    make_user(ADMIN)
    assert cli(["make-admin", ADMIN]) == 0
    return two_factor_login(client, ADMIN, clock)
