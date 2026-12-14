"""Throwaway database and storage for tests and verification scripts.

Creates a uniquely named database on the configured server, applies the real Alembic
migrations and always drops it again. The application database is never touched.
"""

import os
import shutil
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text

from app.core.config import BACKEND_DIR, get_settings
from app.database.session import get_engine, get_sessionmaker

PREFIX = "threatplatform_test_"


def _reset() -> None:
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    for cached in (get_sessionmaker, get_engine, get_settings):
        cached.cache_clear()


@contextmanager
def temporary_environment(**overrides: str) -> Iterator[Path]:
    """Point the application, and its job subprocesses, at disposable resources."""
    original = make_url(get_settings().database_url)
    name = PREFIX + uuid.uuid4().hex[:12]
    folder = Path(tempfile.mkdtemp(prefix=PREFIX))
    (folder / "datasets").mkdir()
    admin = create_engine(original, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    values = {
        "TP_DATABASE_URL": original.set(database=name).render_as_string(hide_password=False),
        "TP_STORAGE_ROOT": str(folder / "storage"),
        "TP_DATASETS_ROOT": str(folder / "datasets"),
        "TP_JOB_POLL_SECONDS": "0.1",
        **overrides,
    }
    previous = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    _reset()
    try:
        command.upgrade(Config(BACKEND_DIR / "alembic.ini"), "head")
        yield folder
    finally:
        _reset()
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()
        shutil.rmtree(folder, onerror=_remove_read_only)


def _remove_read_only(function, path, _error) -> None:
    os.chmod(path, 0o700)
    function(path)
