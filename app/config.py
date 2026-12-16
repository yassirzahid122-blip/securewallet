"""Application settings, read from environment variables (or a local .env file).

Keeping settings outside the code means no secret is ever committed, and the same
code runs on a laptop, in CI and in production with different values.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"

    postgres_user: str
    # SecretStr hides the value in logs, reprs and error messages (shows '**********').
    postgres_password: SecretStr
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    redis_url: str = "redis://localhost:6379/0"

    @property
    def database_url(self) -> URL:
        # URL.create escapes special characters in the password, unlike an f-string.
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    """Load settings once and reuse them (also easy to override in tests)."""
    return Settings()  # type: ignore[call-arg]  # values come from the environment
