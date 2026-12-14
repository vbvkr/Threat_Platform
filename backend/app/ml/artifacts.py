"""Saving and loading model artifacts.

Artifacts are joblib files, which can run code when loaded. They are therefore only ever
written by this application, never accepted from a client, and the stored SHA-256 must match
before a file is opened.
"""

import hashlib
import io
import os
import platform
import stat
import threading
import uuid
from collections import OrderedDict
from importlib.metadata import version
from pathlib import Path

import joblib

from app.core import storage
from app.core.errors import AppError
from app.models import ModelVersion, StoredFile

FILENAME = "model.joblib"
LIBRARIES = ("scikit-learn", "xgboost", "lightgbm", "catboost", "numpy", "pandas")
CACHE_SIZE = 3


def library_versions() -> dict[str, str]:
    return {"python": platform.python_version(), **{n: version(n) for n in LIBRARIES}}


def save(bundle, model_id: uuid.UUID) -> StoredFile:
    """Write an artifact into its own new folder. An existing file is never replaced."""
    folder = storage.area_root("models") / str(model_id)
    folder.mkdir(parents=True, exist_ok=False)
    path = folder / FILENAME
    joblib.dump(bundle, path, compress=3)
    os.chmod(path, stat.S_IREAD)
    return StoredFile(
        area="models", relative_path=f"{model_id}/{FILENAME}", original_filename=FILENAME, format="joblib",
        size_bytes=path.stat().st_size, sha256=storage.sha256_file(path),
    )


def discard(model_id: uuid.UUID) -> None:
    """Remove the artifact of a model that was never committed to the registry."""
    path = storage.area_root("models") / str(model_id) / FILENAME
    if path.exists():
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        path.unlink()
    if path.parent.exists():
        path.parent.rmdir()


def read_verified(path: Path, sha256: str):
    if not path.is_file():
        raise AppError("artifact_missing", "The model artifact is missing from disk.", 410)
    # Hash and load the same bytes, so the file cannot change in between.
    content = path.read_bytes()
    if hashlib.sha256(content).hexdigest() != sha256:
        raise AppError("artifact_modified", "The model artifact does not match its recorded hash.", 409)
    return joblib.load(io.BytesIO(content))


class BundleCache:
    """Keeps the most recently used models in memory."""

    def __init__(self, size: int = CACHE_SIZE):
        self._size, self._lock, self._items = size, threading.Lock(), OrderedDict()

    def get(self, model: ModelVersion):
        with self._lock:
            if model.id not in self._items:
                trained, current = model.details.get("libraries", {}), library_versions()
                changed = {n: (v, current.get(n)) for n, v in trained.items() if n in LIBRARIES[:4] and current.get(n) != v}
                if changed:
                    raise AppError("library_mismatch", f"The model was saved with other library versions: {changed}", 409)
                path = storage.resolve(model.artifact.area, model.artifact.relative_path)
                self._items[model.id] = read_verified(path, model.artifact.sha256)
            self._items.move_to_end(model.id)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
            return self._items[model.id]

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


bundles = BundleCache()
