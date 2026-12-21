"""Application settings, read from environment variables (or a local .env file).

Keeping settings outside the code means no secret is ever committed, and the same
code runs on a laptop, in CI and in production with different values.
"""

from functools import lru_cache
from typing import Literal, Self

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"

    # Either one connection string (what hosted databases such as Neon hand out)...
    database_url_override: SecretStr | None = Field(default=None, validation_alias="DATABASE_URL")
    # ...or the separate parts, as in docker-compose.yml. One of the two is required.
    postgres_user: str | None = None
    # SecretStr hides the value in logs, reprs and error messages (shows '**********').
    postgres_password: SecretStr | None = None
    postgres_db: str | None = None
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    # Connections kept open to PostgreSQL, plus extra ones allowed under load. A request
    # waits for a free connection when all are busy, so this caps load on the database.
    db_pool_size: int = 10
    db_max_overflow: int = 20

    redis_url: str = "redis://localhost:6379/0"

    # How many proxies of our own stand in front of the app (see docs/deploy.md). The client IP is
    # then read from X-Forwarded-For, counting that many entries from the right: entries
    # further left were written by the client and can be anything. 0 = no proxy.
    trusted_proxy_hops: int = Field(default=0, ge=0)
    # Which sites may show the Swagger page inside a frame. 'none' everywhere by default;
    # the Hugging Face Space page embeds the app, so production sets its address here.
    docs_frame_ancestors: str = "'none'"

    # Signs the access tokens. Anyone who knows it can make valid tokens, so it lives
    # only in the environment, and must be long and random.
    jwt_secret: SecretStr
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    # The web app keeps its refresh token in this cookie (see app/api/session_cookie.py).
    # Secure: sent over HTTPS only. Browsers count http://localhost as secure, so local
    # development still works; turn it off only for a plain-HTTP test host.
    refresh_cookie_name: str = "sw_refresh"
    refresh_cookie_secure: bool = True
    # GET /metrics for Prometheus. Off by default: request counts and error rates are for
    # the bank's own monitoring, not the public. Docker Compose turns it on.
    metrics_enabled: bool = False
    # Lifetime of the token that sits between the password step and the 2FA code step.
    mfa_token_minutes: int = 5

    # Encrypts users' 2FA secrets in the database (a Fernet key). A stolen copy of the
    # database alone cannot then produce valid codes.
    totp_encryption_key: SecretStr
    # The name authenticator apps show next to the codes: the bank the customer sees.
    totp_issuer: str = "Atlas Savings & Trust"

    # Brute-force protection. Rate limits (Redis) count requests per IP or user per
    # minute; the lockout (PostgreSQL) counts wrong passwords or codes per account.
    login_attempts_per_minute: int = 10
    registrations_per_minute: int = 10
    transfers_per_minute: int = 30
    # Checking who owns a wallet number. Low enough that nobody can walk through every
    # number to collect names, high enough for someone typing a few numbers by hand.
    recipient_lookups_per_minute: int = 20
    # Each check upload is up to 10 MB of photos to decode: a few a minute is plenty.
    check_deposits_per_minute: int = 5
    messages_per_minute: int = 10
    # Most an account can send to other people in 24 hours (2,000,000 = 20,000.00 MAD),
    # unless an admin set a different limit on that account. Caps what a thief with a
    # stolen session can take. Moves between your own accounts don't count.
    daily_send_limit: int = 2_000_000
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    # Fraud rules (app/services/fraud.py). They raise alerts for an admin; they don't block.
    fraud_velocity_limit: int = 5  # more transfers than this from a wallet in 60 s
    fraud_unusual_factor: int = 5  # more than 5 times the wallet's average transfer...
    fraud_unusual_min_amount: int = 100_000  # ...and at least 1,000.00 MAD
    fraud_min_history: int = 5  # transfers needed before an average means anything
    fraud_large_amount: int = 200_000  # 2,000.00 MAD: "large" for the new-device rule
    fraud_new_device_hours: int = 24

    @field_validator("jwt_secret")
    @classmethod
    def jwt_secret_is_long(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return value

    @field_validator("totp_encryption_key")
    @classmethod
    def totp_key_is_a_fernet_key(cls, value: SecretStr) -> SecretStr:
        try:
            Fernet(value.get_secret_value())
        except ValueError:
            raise ValueError(
                "TOTP_ENCRYPTION_KEY must be a Fernet key: 32 random bytes, url-safe base64"
            ) from None
        return value

    @model_validator(mode="after")
    def database_is_configured(self) -> Self:
        parts = (self.postgres_user, self.postgres_password, self.postgres_db)
        if self.database_url_override is None and None in parts:
            raise ValueError(
                "set DATABASE_URL, or POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB"
            )
        return self

    @property
    def database_url(self) -> URL:
        if self.database_url_override is not None:
            # Hosts write postgres:// or postgresql://; SQLAlchemy must be told the driver.
            # Query options such as ?sslmode=require are kept and passed to psycopg.
            url = make_url(self.database_url_override.get_secret_value())
            return url.set(drivername="postgresql+psycopg")
        if self.postgres_password is None:  # ruled out by the validator; this tells mypy
            raise ValueError("POSTGRES_PASSWORD is not set")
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
    return Settings()
