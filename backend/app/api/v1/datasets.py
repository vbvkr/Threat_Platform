"""Dataset management endpoints."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, UploadFile
from sqlalchemy import select

from app.api.deps import Db, Paging, like
from app.core.errors import Conflict, NotFound
from app.database.listing import paginate
from app.models import CompatibilityCheck, Dataset, DatasetSplit, DatasetVersion, PreprocessingConfigRecord, StoredFile
from app.schemas.api import (
    CompatibilityOut,
    CompatibilityRequest,
    DatasetAccepted,
    DatasetOut,
    DatasetRegister,
    JobOut,
    Page,
    PreviewOut,
    ProfileOut,
    SchemaView,
    SplitOut,
    SplitRequest,
    VersionOut,
)
from app.services import datasets, jobs

router = APIRouter(prefix="/datasets", tags=["Datasets"])
VersionQuery = Annotated[int | None, Query(ge=1, description="Defaults to the latest version")]


@router.post("/uploads", status_code=202, response_model=DatasetAccepted, summary="Upload a CSV or Parquet file")
def upload_dataset(
    db: Db,
    file: Annotated[UploadFile, File(description="CSV (UTF-8) or Parquet")],
    name: Annotated[str | None, Form(max_length=200)] = None,
    description: Annotated[str | None, Form(max_length=2000)] = None,
):
    """Stores the file after structural checks and queues full validation and profiling."""
    dataset, job = datasets.upload(db, file.file, file.filename, name, description)
    return {"dataset": dataset, "job": job}


@router.post("/register", status_code=202, response_model=JobOut, summary="Register a file from the datasets folder")
def register_dataset(db: Db, body: DatasetRegister):
    job = jobs.enqueue(db, "dataset_register", body.model_dump())
    db.commit()
    return job


@router.get("", response_model=Page[DatasetOut], summary="List datasets and upload history")
def list_datasets(
    db: Db,
    paging: Paging,
    kind: Literal["primary", "uploaded", "registered"] | None = None,
    status: Literal["pending", "processing", "ready", "failed"] | None = None,
    format: Literal["csv", "parquet"] | None = None,
    search: Annotated[str | None, Query(max_length=200, description="Text in the dataset name")] = None,
    archived: bool = False,
):
    stmt = select(Dataset).where(Dataset.archived_at.is_not(None) if archived else Dataset.archived_at.is_(None))
    if kind:
        stmt = stmt.where(Dataset.kind == kind)
    if search:
        stmt = stmt.where(Dataset.name.ilike(like(search), escape="\\"))
    if status:
        stmt = stmt.where(Dataset.versions.any(DatasetVersion.status == status))
    if format:
        stmt = stmt.where(Dataset.versions.any(DatasetVersion.file.has(StoredFile.format == format)))
    sortable = {"created_at": Dataset.created_at, "updated_at": Dataset.updated_at, "name": Dataset.name}
    return paginate(db, stmt, paging, sortable, "created_at")


@router.get("/{dataset_id}", response_model=DatasetOut)
def read_dataset(db: Db, dataset_id: uuid.UUID):
    return datasets.get_dataset(db, dataset_id)


@router.delete("/{dataset_id}", status_code=204, summary="Delete an uploaded dataset and its files")
def delete_dataset(db: Db, dataset_id: uuid.UUID):
    datasets.delete(db, dataset_id)


@router.post("/{dataset_id}/archive", response_model=DatasetOut)
def archive_dataset(db: Db, dataset_id: uuid.UUID):
    return datasets.set_archived(db, dataset_id, True)


@router.post("/{dataset_id}/restore", response_model=DatasetOut)
def restore_dataset(db: Db, dataset_id: uuid.UUID):
    return datasets.set_archived(db, dataset_id, False)


@router.get("/{dataset_id}/versions", response_model=list[VersionOut])
def list_versions(db: Db, dataset_id: uuid.UUID):
    return datasets.get_dataset(db, dataset_id).versions


@router.post("/{dataset_id}/versions", status_code=202, response_model=DatasetAccepted)
def upload_version(db: Db, dataset_id: uuid.UUID, file: UploadFile):
    """Adds a new file version to an uploaded dataset. Earlier versions are kept."""
    dataset, job = datasets.upload(db, file.file, file.filename, dataset=datasets.get_dataset(db, dataset_id))
    return {"dataset": dataset, "job": job}


@router.get("/{dataset_id}/schema", response_model=SchemaView)
def read_schema(db: Db, dataset_id: uuid.UUID, version: VersionQuery = None):
    item = datasets.get_version(db, dataset_id, version)
    return {
        "dataset_id": dataset_id,
        "version": item.version,
        "types_final": all(c["type"] for c in item.columns),
        "columns": item.columns,
    }


@router.get("/{dataset_id}/preview", response_model=PreviewOut)
def read_preview(
    db: Db,
    dataset_id: uuid.UUID,
    version: VersionQuery = None,
    offset: Annotated[int, Query(ge=0, le=datasets.MAX_PREVIEW_OFFSET)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Real rows in file order. NaN and infinity are returned as text because JSON has no such numbers."""
    return datasets.preview_rows(datasets.get_version(db, dataset_id, version), offset, limit)


@router.get("/{dataset_id}/profile", response_model=ProfileOut)
def read_profile(db: Db, dataset_id: uuid.UUID, version: VersionQuery = None):
    item = datasets.get_version(db, dataset_id, version)
    profile = datasets.latest_profile(db, item)
    if profile is None:
        raise Conflict(
            "not_profiled", "No completed profile exists.", {"status": item.status, "reason": item.status_message}
        )
    return profile


@router.post("/{dataset_id}/profile", status_code=202, response_model=JobOut)
def run_profile(db: Db, dataset_id: uuid.UUID, version: VersionQuery = None):
    item = datasets.get_version(db, dataset_id, version)
    for job in jobs.active_jobs(db, dataset_id):
        if job.type == "dataset_profile" and job.payload.get("dataset_version_id") == str(item.id):
            raise Conflict("already_running", "This version is already being profiled.", {"job_id": job.id})
    job = jobs.enqueue_profile(db, item.dataset, item)
    db.commit()
    return job


@router.post("/{dataset_id}/compatibility", response_model=CompatibilityOut)
def check_compatibility(db: Db, dataset_id: uuid.UUID, body: CompatibilityRequest, version: VersionQuery = None):
    """Compares a profiled dataset with a registered feature schema and stores the result."""
    return datasets.run_compatibility(db, datasets.get_version(db, dataset_id, version), body.feature_schema_id)


@router.get("/{dataset_id}/compatibility", response_model=list[CompatibilityOut])
def list_compatibility(db: Db, dataset_id: uuid.UUID):
    dataset = datasets.get_dataset(db, dataset_id)
    return db.scalars(
        select(CompatibilityCheck)
        .where(CompatibilityCheck.dataset_version_id.in_([v.id for v in dataset.versions]))
        .order_by(CompatibilityCheck.created_at.desc())
        .limit(100)
    ).all()


@router.post("/{dataset_id}/splits", status_code=202, response_model=JobOut, summary="Build a reproducible split")
def create_split(db: Db, dataset_id: uuid.UUID, body: SplitRequest, version: VersionQuery = None):
    item = datasets.get_version(db, dataset_id, version)
    if item.status != "ready":
        raise Conflict("not_profiled", "The dataset must finish profiling before it can be split.")
    if db.get(PreprocessingConfigRecord, body.preprocessing_config_id) is None:
        raise NotFound("Preprocessing configuration", body.preprocessing_config_id)
    payload = {"dataset_version_id": str(item.id), "preprocessing_config_id": str(body.preprocessing_config_id)}
    job = jobs.enqueue(db, "dataset_split", payload, dataset_id)
    db.commit()
    return job


@router.get("/{dataset_id}/splits", response_model=list[SplitOut])
def list_splits(db: Db, dataset_id: uuid.UUID):
    dataset = datasets.get_dataset(db, dataset_id)
    return db.scalars(
        select(DatasetSplit)
        .where(DatasetSplit.dataset_version_id.in_([v.id for v in dataset.versions]))
        .order_by(DatasetSplit.created_at.desc())
    ).all()
