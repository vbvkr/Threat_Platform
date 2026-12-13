"""Alembic environment. The connection always comes from application settings."""

from alembic import context

from app import models  # noqa: F401  (registers every table)
from app.database.base import Base
from app.database.session import get_engine

if context.is_offline_mode():
    raise SystemExit("Offline SQL generation is not configured; run against a database.")

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
