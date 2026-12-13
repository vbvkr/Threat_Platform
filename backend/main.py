"""Server entry point: python -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000"""

from app.main import app

__all__ = ["app"]
