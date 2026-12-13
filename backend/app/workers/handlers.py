"""Work executed inside job subprocesses."""

import os
import shutil
import stat
import uuid
from collections.abc import Callable
from typing import Any, Protocol

from sqlalchemy import select

from app.core import storage
from app.core.errors import AppError, Conflict
from app.data import cic
from app.data.preprocessing import PreprocessingConfig
from app.data.profiling import PROFILER_VERSION, profile_source
from app.data.splitting import MANIFEST, STRATEGY, build_split
from app.database.session import session_scope
from app.models import DatasetProfile, DatasetSplit, DatasetVersion, PreprocessingConfigRecord, StoredFile
from app.services import datasets, jobs
from app.services.schema_registry import register_schema


class Context(Protocol):
    job_id: uuid.UUID

    def progress(self, current: int | None, total: int | None, message: str) -> None: ...


def _version(session, version_id: str) -> DatasetVersion:
    version = session.get(DatasetVersion, uuid.UUID(version_id))
    if version is None:
        raise AppError("dataset_missing", "The dataset no longer exists.", 404)
    return version


def profile_dataset(ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as session:
        version = _version(session, payload["dataset_version_id"])
        if version.status != "ready":
            version.status, version.status_message = "processing", None
        source = datasets.version_source(version)
        is_primary = version.dataset.kind == "primary"

    profile = profile_source(source, ctx.progress)
    if is_primary:
        profile["cic_inventory"] = cic.build_inventory(source, ctx.progress)

    with session_scope() as session:
        version = _version(session, payload["dataset_version_id"])
        version.columns = source.columns
        version.row_count, version.column_count = profile["row_count"], profile["column_count"]
        version.status, version.status_message = "ready", None
        record = DatasetProfile(
            dataset_version_id=version.id, job_id=ctx.job_id, profiler_version=PROFILER_VERSION, profile=profile
        )
        session.add(record)
        session.flush()
        return {"profile_id": str(record.id), "row_count": profile["row_count"], "column_count": profile["column_count"]}


def register_dataset(ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
    """Hash and register a file from the datasets folder, then queue its profile."""
    ctx.progress(None, None, "Hashing file")
    with session_scope() as session:
        dataset, version, created = datasets.register_local(session, payload["relative_path"], payload["name"])
        profile_job = jobs.enqueue_profile(session, dataset, version) if created else None
        return {
            "dataset_id": str(dataset.id),
            "created": created,
            "profile_job_id": str(profile_job.id) if profile_job else None,
        }


def split_dataset(ctx: Context, payload: dict[str, Any]) -> dict[str, Any]:
    with session_scope() as session:
        version = _version(session, payload["dataset_version_id"])
        if version.status != "ready":
            raise Conflict("not_profiled", "The dataset must finish profiling before it can be split.")
        record = session.get(PreprocessingConfigRecord, uuid.UUID(payload["preprocessing_config_id"]))
        config = PreprocessingConfig.model_validate(record.config)
        existing = session.scalar(
            select(DatasetSplit).where(
                DatasetSplit.dataset_version_id == version.id, DatasetSplit.preprocessing_config_id == record.id
            )
        )
        if existing:
            return {"split_id": str(existing.id), "created": False}
        source, source_sha256 = datasets.version_source(version), version.file.sha256
        schema_name = datasets.schema_name_for(version.dataset)
        config_id, is_primary = record.id, version.dataset.kind == "primary"

    # The job id names the folder, so a retry replaces its own partial output.
    folder_name = str(ctx.job_id)
    folder = storage.area_root("splits") / folder_name
    shutil.rmtree(folder, ignore_errors=True)
    try:
        fitted, summary = build_split(source, config, folder, source_sha256, ctx.progress)
        with session_scope() as session:
            schema, _ = register_schema(
                session,
                schema_name,
                [
                    {"name": n, "data_type": "float", "unit": cic.feature_unit(n) if is_primary else None}
                    for n in fitted.features
                ],
                description="Model input features selected on the training split",
                requirements={
                    "valid_ranges": {n: list(r) for n, r in config.valid_ranges.items() if n in fitted.features},
                    "infinite_values": config.infinite_values,
                    "missing_values": config.missing_values,
                    "scaling": config.scaling,
                },
            )
            manifest = folder / MANIFEST
            file = StoredFile(
                area="splits",
                relative_path=f"{folder_name}/{MANIFEST}",
                original_filename=MANIFEST,
                format="parquet",
                size_bytes=manifest.stat().st_size,
                sha256=storage.sha256_file(manifest),
            )
            session.add(file)
            session.flush()
            summary["file_sha256"] = {
                p.name: storage.sha256_file(p) for p in sorted(folder.iterdir()) if p.name != MANIFEST
            }
            split = DatasetSplit(
                dataset_version_id=uuid.UUID(payload["dataset_version_id"]),
                preprocessing_config_id=config_id,
                feature_schema_id=schema.id,
                manifest_file_id=file.id,
                job_id=ctx.job_id,
                seed=config.seed,
                strategy=STRATEGY,
                train_rows=summary["rows"]["train"],
                validation_rows=summary["rows"]["validation"],
                test_rows=summary["rows"]["test"],
                summary=summary,
            )
            session.add(split)
            session.flush()
            result = {"split_id": str(split.id), "created": True, "rows": summary["rows"]}
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    for path in folder.iterdir():
        os.chmod(path, stat.S_IREAD)
    return result


HANDLERS: dict[str, Callable[[Context, dict[str, Any]], dict[str, Any]]] = {
    "dataset_profile": profile_dataset,
    "dataset_register": register_dataset,
    "dataset_split": split_dataset,
}
