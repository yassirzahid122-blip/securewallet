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
