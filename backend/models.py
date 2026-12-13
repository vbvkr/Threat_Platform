"""Compatibility names for the original route modules. The implementation is in app.models."""

from app.database.base import Base
from app.models import Flow, Investigation

__all__ = ["Base", "Flow", "Investigation"]
