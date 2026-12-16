"""Integration tests run against a real PostgreSQL in a throwaway Docker container.

Testcontainers starts the container once per test run, our Alembic migrations build the
schema in it (so the migrations are tested too), and every test starts from empty tables.
"""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from testcontainers.community.postgres import PostgresContainer

from app import db
from app.config import get_settings
from app.main import app

ROOT = Path(__file__).resolve().parents[2]


def _clear_cached_settings() -> None:
    get_settings.cache_clear()
    db.get_engine.cache_clear()
    db.get_sessionmaker.cache_clear()


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    with PostgresContainer("postgres:17-alpine", driver="psycopg") as postgres:
        patch = pytest.MonkeyPatch()
        patch.setenv("POSTGRES_HOST", postgres.get_container_host_ip())
        patch.setenv("POSTGRES_PORT", str(postgres.get_exposed_port(5432)))
        patch.setenv("POSTGRES_USER", postgres.username)
        patch.setenv("POSTGRES_PASSWORD", postgres.password)
        patch.setenv("POSTGRES_DB", postgres.dbname)
        _clear_cached_settings()

        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        yield

        db.get_engine().dispose()
        patch.undo()
        _clear_cached_settings()


@pytest.fixture(autouse=True)
def empty_tables() -> Iterator[None]:
    """After each test, remove its data but keep the system wallet the migration created.

    TRUNCATE is a table-level admin command, so the ledger's row-level insert-only
    trigger (which blocks UPDATE and DELETE) does not fire for it.
    """
    yield
    with db.get_engine().begin() as connection:
        connection.execute(text("TRUNCATE ledger_entries, transfers, refresh_tokens"))
        connection.execute(text("DELETE FROM wallets WHERE kind = 'user'"))
        connection.execute(text("DELETE FROM users"))


@pytest.fixture
def client() -> TestClient:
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
