"""Settings for every test run.

Environment variables win over the .env file, so tests use these fixed values and never
depend on a developer's local .env (or need one in CI). Integration tests replace the
POSTGRES_* values with those of their throwaway database container.
"""

import os

os.environ.update(
    {
        "APP_ENV": "test",
        "POSTGRES_USER": "test",
        "POSTGRES_PASSWORD": "test",
        "POSTGRES_DB": "test",
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PORT": "5432",
        "JWT_SECRET": "test-only-secret-that-is-long-enough-0123456789",
        "ACCESS_TOKEN_MINUTES": "15",
        "REFRESH_TOKEN_DAYS": "7",
        # A fixed, valid Fernet key used only by tests.
        "TOTP_ENCRYPTION_KEY": "dGVzdC1vbmx5LWtleS10aGF0LWlzLTMyLWJ5dGVzISE=",
    }
)
