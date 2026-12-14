"""Local file storage: fixed areas, safe names, hashing and atomic writes.

The database stores an area name plus a relative path. Paths supplied by clients
are never used directly.
"""

import hashlib
import logging
import os
import re
import shutil
import stat
import uuid
from pathlib import Path
from typing import BinaryIO

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

# Folders below the storage root. The extra area "original" is the datasets folder,
# which the application only ever reads.
AREAS = ("uploads", "processed", "splits", "models", "pcap", "evidence", "reports", "archive", "logs", "tmp")
CHUNK = 1024 * 1024
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10))}


def area_root(area: str) -> Path:
    settings = get_settings()
    if area == "original":
        return settings.datasets_root.resolve()
    if area not in AREAS:
        raise ValueError(f"Unknown storage area: {area}")
    return (settings.storage_root / area).resolve()


def ensure_areas() -> None:
    for area in AREAS:
        area_root(area).mkdir(parents=True, exist_ok=True)


def resolve(area: str, relative_path: str) -> Path:
    """Return an absolute path, refusing anything outside the area."""
    root = area_root(area)
    if not relative_path or "\x00" in relative_path or ":" in relative_path:
        raise AppError("unsafe_path", "The file path is not allowed.")
    path = (root / relative_path).resolve()
    if path == root or not path.is_relative_to(root):
        raise AppError("unsafe_path", "The file path is not allowed.")
    return path


def relative_to_area(area: str, path: Path) -> str:
    return path.resolve().relative_to(area_root(area)).as_posix()


def sanitise_filename(name: str | None, fallback: str = "file") -> str:
    """Reduce a client-supplied name to a safe Windows file name, keeping its extension."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[^A-Za-z0-9._ ()-]+", "_", base).rstrip(" .")
    stem, dot, suffix = base.rpartition(".")
    if not dot:
        stem, suffix = base, ""
    stem = stem.strip(" .") or fallback
    if stem.split(".")[0].upper() in _WINDOWS_RESERVED:
        stem = f"_{stem}"
    return f"{stem[:100]}.{suffix[:10]}" if suffix else stem[:100]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def receive_stream(stream: BinaryIO, limit: int) -> tuple[Path, int, str]:
    """Copy an untrusted stream to a temporary file. Returns (path, size, sha256)."""
    target = area_root("tmp") / f"{uuid.uuid4().hex}.part"
    target.parent.mkdir(parents=True, exist_ok=True)
    digest, size = hashlib.sha256(), 0
    try:
        with open(target, "wb") as handle:
            while chunk := stream.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise AppError(
                        "file_too_large", f"The file exceeds the {limit // (1024 * 1024)} MB limit.", 413
                    )
                digest.update(chunk)
                handle.write(chunk)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    return target, size, digest.hexdigest()


def remove_tree(area: str, relative_dir: str) -> None:
    shutil.rmtree(resolve(area, relative_dir))


def remove_file(area: str, relative_path: str) -> None:
    """Remove a file whose record is already deleted. A failure leaves an unused file, so it is only logged."""
    path = resolve(area, relative_path)
    try:
        if path.exists():
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            path.unlink()
    except OSError:
        logger.exception("Could not remove %s", path)


def write_text_atomic(path: Path, text: str) -> None:
    """Write text so that readers never see a partial file."""
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)
