"""Dataset registration, upload, lookup, archival and deletion."""

import logging
import os
import re
import uuid
from pathlib import Path
from typing import Any, BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.data.reader import FORMATS, ReadLimits, TabularSource, open_source, preview
from app.database.base import utcnow
from app.models import (
    CompatibilityCheck,
    Dataset,
    DatasetProfile,
    DatasetSplit,
    DatasetVersion,
    FeatureSchema,
    Job,
    StoredFile,
)
from app.services import jobs
from app.services.schema_registry import check_compatibility

logger = logging.getLogger(__name__)
MAX_PREVIEW_OFFSET = 100_000


def read_limits() -> ReadLimits:
    settings = get_settings()
    return ReadLimits(
        max_columns=settings.max_upload_columns,
        max_rows=settings.max_upload_rows,
        max_uncompressed_bytes=settings.max_uncompressed_mb * 1024 * 1024,
    )


def detect_format(filename: str) -> str:
    fmt = FORMATS.get(Path(filename).suffix.lower())
    if fmt is None:
        raise AppError("unsupported_format", "Only .csv and .parquet files are supported.", 415)
    return fmt


def check_signature(path: Path, fmt: str) -> None:
    """The content must match the extension; names are not trusted."""
    with open(path, "rb") as handle:
        head = handle.read(4)
        size = handle.seek(0, os.SEEK_END)
        handle.seek(max(0, size - 4))
        tail = handle.read(4)
    if size == 0:
        raise AppError("empty_file", "The file is empty.", 422)
    if fmt == "parquet" and (size < 12 or head != b"PAR1" or tail != b"PAR1"):
        raise AppError("invalid_parquet", "The file is not a complete Parquet file.", 422)
    if fmt == "csv" and head == b"PAR1":
        raise AppError("invalid_csv", "The file is a Parquet file with a .csv name.", 422)


def get_dataset(session: Session, dataset_id: uuid.UUID) -> Dataset:
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise NotFound("Dataset", dataset_id)
    return dataset


def get_version(session: Session, dataset_id: uuid.UUID, number: int | None = None) -> DatasetVersion:
    dataset = get_dataset(session, dataset_id)
    if number is None:
        return dataset.current
    for version in dataset.versions:
        if version.version == number:
            return version
    raise NotFound("Dataset version", number)


def version_source(version: DatasetVersion) -> TabularSource:
    path = storage.resolve(version.file.area, version.file.relative_path)
    if not path.is_file():
        raise AppError("file_missing", "The stored dataset file is missing from disk.", 410)
    return open_source(path, version.file.format, read_limits(), version.columns, version.read_options)


def _find_same_file(session: Session, sha256: str) -> DatasetVersion | None:
    return session.scalar(
        select(DatasetVersion).join(StoredFile, DatasetVersion.file_id == StoredFile.id).where(StoredFile.sha256 == sha256)
    )


def add_version(session: Session, dataset: Dataset, file: StoredFile, source: TabularSource) -> DatasetVersion:
    number = max((v.version for v in dataset.versions), default=0) + 1
    version = DatasetVersion(
        version=number,
        file=file,
        columns=source.columns,
        column_count=len(source.columns),
        row_count=source.row_count,
        read_options=source.read_options,
    )
    dataset.versions.append(version)
    session.flush()
    return version


def upload(
    session: Session,
    stream: BinaryIO,
    filename: str | None,
    name: str | None = None,
    description: str | None = None,
    dataset: Dataset | None = None,
) -> tuple[Dataset, Job]:
    """Store an untrusted file, check its structure and queue full profiling."""
    if dataset and dataset.kind != "uploaded":
        raise Conflict("read_only_dataset", "New versions can only be added to uploaded datasets.")
    safe_name = storage.sanitise_filename(filename, "dataset")
    fmt = detect_format(safe_name)
    temporary, size, sha256 = storage.receive_stream(stream, get_settings().max_upload_bytes)
    final: Path | None = None
    try:
        check_signature(temporary, fmt)
        source = open_source(temporary, fmt, read_limits())
        if same := _find_same_file(session, sha256):
            raise Conflict(
                "duplicate_file",
                "This exact file is already stored.",
                {"dataset_id": same.dataset_id, "version": same.version},
            )
        relative = f"{uuid.uuid4().hex}/{safe_name}"
        final = storage.resolve("uploads", relative)
        final.parent.mkdir(parents=True)
        os.replace(temporary, final)
        if dataset is None:
            dataset = Dataset(
                name=(name or "").strip() or Path(safe_name).stem,
                kind="uploaded",
                description=description,
                provenance={"source": "user upload", "original_filename": Path(filename or "").name[:255]},
            )
            session.add(dataset)
            session.flush()
        stored = StoredFile(
            area="uploads", relative_path=relative, original_filename=safe_name, format=fmt, size_bytes=size, sha256=sha256
        )
        version = add_version(session, dataset, stored, source)
        job = jobs.enqueue_profile(session, dataset, version)
        session.commit()
    except BaseException:
        session.rollback()
        temporary.unlink(missing_ok=True)
        if final is not None and final.parent.exists():
            storage.remove_tree("uploads", final.parent.name)
        raise
    logger.info("dataset uploaded", extra={"dataset_id": str(dataset.id), "size_bytes": size, "format": fmt})
    return dataset, job


def register_local(
    session: Session, relative_path: str, name: str, kind: str = "registered", provenance: dict | None = None
) -> tuple[Dataset, DatasetVersion, bool]:
    """Register a file that already sits in the datasets folder, without copying it."""
    path = storage.resolve("original", relative_path)
    if not path.is_file():
        raise NotFound("File", relative_path)
    fmt = detect_format(path.name)
    check_signature(path, fmt)
    source = open_source(path, fmt, read_limits())
    sha256 = storage.sha256_file(path)
    if same := _find_same_file(session, sha256):
        return same.dataset, same, False
    dataset = Dataset(name=name, kind=kind, provenance=provenance or {"source": "local datasets folder"})
    session.add(dataset)
    session.flush()
    stored = StoredFile(
        area="original",
        relative_path=storage.relative_to_area("original", path),
        original_filename=path.name,
        format=fmt,
        size_bytes=path.stat().st_size,
        sha256=sha256,
    )
    return dataset, add_version(session, dataset, stored, source), True


def set_archived(session: Session, dataset_id: uuid.UUID, archived: bool) -> Dataset:
    dataset = get_dataset(session, dataset_id)
    if dataset.kind == "primary" and archived:
        raise Conflict("primary_dataset", "The primary dataset cannot be archived.")
    dataset.archived_at = (dataset.archived_at or utcnow()) if archived else None
    session.commit()
    return dataset


def delete(session: Session, dataset_id: uuid.UUID) -> None:
    """Delete an uploaded dataset and its files. Original files are never deleted."""
    dataset = get_dataset(session, dataset_id)
    if dataset.kind != "uploaded":
        raise Conflict("read_only_dataset", "Only uploaded datasets can be deleted.")
    if jobs.active_jobs(session, dataset_id):
        raise Conflict("dataset_busy", "Cancel or wait for the running jobs of this dataset first.")
    version_ids = [v.id for v in dataset.versions]
    if session.scalar(select(DatasetSplit.id).where(DatasetSplit.dataset_version_id.in_(version_ids)).limit(1)):
        raise Conflict("dataset_in_use", "A saved split uses this dataset. Archive it instead.")
    from app.models import HistoricalAnalysis, InferenceRun
    from app.services import cases

    for version_id in version_ids:
        cases.refuse_if_protected(session, "dataset", version_id)
    files = [v.file for v in dataset.versions]
    # Predictions and comparisons of the dataset are deleted with it, so their files must go too.
    outputs = session.scalars(select(StoredFile).where(
        StoredFile.id.in_(select(InferenceRun.output_file_id).where(InferenceRun.dataset_version_id.in_(version_ids)))
        | StoredFile.id.in_(select(HistoricalAnalysis.changes_file_id).where(HistoricalAnalysis.dataset_version_id.in_(version_ids))))).all()
    session.delete(dataset)
    session.flush()
    for file in (*files, *outputs):
        session.delete(file)
    session.commit()
    for file in outputs:
        storage.remove_file(file.area, file.relative_path)
    for file in files:
        try:
            storage.remove_tree("uploads", file.relative_path.split("/")[0])
        except OSError:
            logger.exception("Could not remove file %s", file.relative_path)


def latest_profile(session: Session, version: DatasetVersion) -> DatasetProfile | None:
    return session.scalar(
        select(DatasetProfile)
        .where(DatasetProfile.dataset_version_id == version.id)
        .order_by(DatasetProfile.created_at.desc())
        .limit(1)
    )


def preview_rows(version: DatasetVersion, offset: int, limit: int) -> dict[str, Any]:
    source = version_source(version)
    return {
        "dataset_id": version.dataset_id,
        "version": version.version,
        "offset": offset,
        "limit": limit,
        "row_count": version.row_count,
        "columns": source.names,
        # Untyped CSV columns are shown as text until profiling has checked every value.
        "types_final": source.typed,
        "rows": preview(source, offset, limit),
    }


def run_compatibility(session: Session, version: DatasetVersion, schema_id: uuid.UUID) -> CompatibilityCheck:
    schema = session.get(FeatureSchema, schema_id)
    if schema is None:
        raise NotFound("Feature schema", schema_id)
    profile = latest_profile(session, version)
    if profile is None:
        raise Conflict("not_profiled", "The dataset must finish profiling before compatibility can be checked.")
    report = check_compatibility(schema, version.columns, profile.profile)
    check = CompatibilityCheck(
        dataset_version_id=version.id, feature_schema_id=schema.id, compatible=report["compatible"], report=report
    )
    session.add(check)
    session.commit()
    return check


def schema_name_for(dataset: Dataset) -> str:
    if dataset.kind == "primary":
        return "cic-flow-features"
    slug = re.sub(r"[^a-z0-9]+", "-", dataset.name.lower()).strip("-")[:60]
    return f"{slug or 'dataset'}-features"
