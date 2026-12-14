"""PostgreSQL engine, sessions and transaction helpers."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    url = get_settings().database_url
    if not url.startswith("postgresql+psycopg://"):
        raise RuntimeError("TP_DATABASE_URL must use the postgresql+psycopg:// driver.")
    return create_engine(
        url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        native_inet_types=False,  # IP addresses as plain text
        connect_args={"connect_timeout": 5, "application_name": "threatplatform"},
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """One transaction: commit on success, roll back on any error."""
    with get_sessionmaker()() as session:
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise


def get_db() -> Iterator[Session]:
    """FastAPI dependency. Services commit explicitly; closing rolls back anything else."""
    with get_sessionmaker()() as session:
        yield session
