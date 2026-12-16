from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.models  # noqa: F401  # imports every model so Base.metadata knows all tables
from app.config import get_settings
from app.db import Base

config = context.config

# Set up Alembic's own logging only when it runs as a command (`alembic upgrade head`).
# When code calls it in-process (the tests do), this would replace the app's logging, and
# by default fileConfig even disables every logger that already exists.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Autogenerate compares this metadata with the real database to write migrations.
target_metadata = Base.metadata

# The URL comes from environment variables (app.config), never from alembic.ini.
database_url = get_settings().database_url


def run_migrations_offline() -> None:
    """Write the migration SQL to stdout instead of running it."""
    context.configure(
        url=database_url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and run the migrations."""
    connectable = create_engine(database_url, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
