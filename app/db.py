"""Database engine, sessions and the base class for all table models."""

from collections.abc import AsyncIterator
from functools import lru_cache

from sqlalchemy import Engine, MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

# A fixed naming pattern for constraints, so Alembic migrations get stable, readable
# names (e.g. "fk_ledger_entries_wallet_id_wallets") instead of random ones per database.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Every table model inherits from this; Alembic reads Base.metadata."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


@lru_cache
def get_engine() -> Engine:
    # Created on first use, not at import, so importing the app never needs a database.
    # pool_pre_ping checks a connection is still alive before handing it out.
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


async def get_session() -> AsyncIterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards.

    It is `async` on purpose, though the session is not: FastAPI runs the cleanup of a
    sync dependency in its shared thread pool (40 threads). Under load, that pool can fill
    with requests waiting for a database connection, while the connections are held by
    requests waiting for a thread to close their session: a deadlock, found by the
    200-parallel-transfers test. Closing the session on the event loop needs no thread.
    """
    with get_sessionmaker()() as session:
        yield session
