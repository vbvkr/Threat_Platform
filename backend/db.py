
"""
THREATSCOPE - Database Configuration

Manages SQLite database connectivity and SQLAlchemy sessions.
"""

from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from models import Base


# ---------------------------------------------------------
# DATABASE CONFIGURATION
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

DATABASE_PATH = BASE_DIR / "threat.db"

DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"


# ---------------------------------------------------------
# DATABASE ENGINE
# ---------------------------------------------------------

engine = create_engine(
    DATABASE_URL,
    connect_args={
        "check_same_thread": False,
    },
    pool_pre_ping=True,
)


# ---------------------------------------------------------
# SESSION CONFIGURATION
# ---------------------------------------------------------

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


# ---------------------------------------------------------
# INITIALISE DATABASE
# ---------------------------------------------------------

def init_db():
    """
    Create all database tables if they do not already exist.

    Existing tables and records are preserved.
    """

    Base.metadata.create_all(bind=engine)
    columns = {c["name"] for c in inspect(engine).get_columns("flows")}
    inv_columns = {c["name"] for c in inspect(engine).get_columns("investigations")}
    if ({'features', 'model_version'} - columns or 'analysis_summary' not in inv_columns) and engine.url.database not in (None, ':memory:'):
        import sqlite3
        from datetime import datetime, timezone
        backup_dir = BASE_DIR / 'backups'
        backup_dir.mkdir(exist_ok=True)
        backup_path = backup_dir / ('threat-before-migration-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f') + '.db')
        with sqlite3.connect(str(engine.url.database)) as source, sqlite3.connect(str(backup_path)) as destination:
            source.backup(destination)
    with engine.begin() as connection:
        for name, kind in [("features", "JSON"), ("model_version", "VARCHAR")]:
            if name not in columns:
                connection.execute(text(f"ALTER TABLE flows ADD COLUMN {name} {kind}"))
    if "analysis_summary" not in {c["name"] for c in inspect(engine).get_columns("investigations")}:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE investigations ADD COLUMN analysis_summary JSON"))


# ---------------------------------------------------------
# DATABASE DEPENDENCY
# ---------------------------------------------------------

def get_db():
    """
    Provide a database session to FastAPI endpoints.

    The session is automatically closed after the request.
    """

    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()
