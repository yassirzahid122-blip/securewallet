import pytest

from app.config import Settings


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("POSTGRES_USER", "wallet")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss/word")
    monkeypatch.setenv("POSTGRES_DB", "walletdb")
    monkeypatch.setenv("POSTGRES_HOST", "db")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    return monkeypatch


def test_settings_read_from_environment(env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert settings.postgres_user == "wallet"
    assert settings.postgres_port == 5432


def test_password_is_hidden_in_repr(env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]

    assert "p@ss/word" not in repr(settings)


def test_database_url_escapes_password(env: pytest.MonkeyPatch) -> None:
    url = Settings(_env_file=None).database_url  # type: ignore[call-arg]

    assert url.drivername == "postgresql+psycopg"
    assert url.password == "p@ss/word"
    # '@' and '/' must be escaped, or they would break the connection string.
    assert "p%40ss%2Fword" in url.render_as_string(hide_password=False)


def test_missing_required_setting_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValueError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_database_url_can_be_one_connection_string(monkeypatch: pytest.MonkeyPatch) -> None:
    # What hosted databases such as Neon hand out: no driver in the scheme, TLS in the query.
    for name in ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://neon:s3cret@ep-x.aws.neon.tech/wallet?sslmode=require"
    )

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    url = settings.database_url

    assert url.drivername == "postgresql+psycopg"
    assert url.host == "ep-x.aws.neon.tech"
    assert url.query["sslmode"] == "require"
    assert "s3cret" not in repr(settings)


def test_old_postgres_scheme_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@host:6543/db")

    url = Settings(_env_file=None).database_url  # type: ignore[call-arg]

    assert (url.drivername, url.port, url.database) == ("postgresql+psycopg", 6543, "db")


def test_database_settings_are_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("POSTGRES_DB", raising=False)

    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings(_env_file=None)  # type: ignore[call-arg]
