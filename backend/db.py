"""Compatibility names for the original route modules. The implementation is in app.database."""

from app.database.session import get_db, get_engine, get_sessionmaker

__all__ = ["get_db", "get_engine", "get_sessionmaker"]
