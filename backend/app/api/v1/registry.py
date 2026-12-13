"""Feature schemas, preprocessing configurations and saved splits."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from app.api.deps import Db, Paging
from app.core import storage
from app.core.errors import AppError, NotFound
from app.data.splitting import verify_split
from app.database.listing import paginate
from app.models import DatasetSplit, FeatureSchema, PreprocessingConfigRecord, StoredFile
from app.schemas.api import (
    ConfigIn,
    ConfigOut,
    FeatureSchemaIn,
    FeatureSchemaOut,
    FeatureSchemaSummary,
    Page,
    SplitOut,
    SplitVerification,
)
from app.services import schema_registry

router = APIRouter(tags=["Schemas and preprocessing"])
NameFilter = Annotated[str | None, Query(max_length=100)]


@router.get("/feature-schemas", response_model=Page[FeatureSchemaSummary])
def list_schemas(db: Db, paging: Paging, name: NameFilter = None):
    stmt = select(FeatureSchema)
    if name:
        stmt = stmt.where(FeatureSchema.name == name)
    sortable = {"created_at": FeatureSchema.created_at, "name": FeatureSchema.name, "version": FeatureSchema.version}
    return paginate(db, stmt, paging, sortable, "created_at")


@router.post("/feature-schemas", status_code=201, response_model=FeatureSchemaOut)
def create_schema(db: Db, body: FeatureSchemaIn, response: Response):
    """Creates the next version, or returns the existing one (200) when the content is identical."""
    schema, created = schema_registry.register_schema(
        db, body.name, [c.model_dump() for c in body.columns], body.description
    )
    db.commit()
    if not created:
        response.status_code = 200
    return schema


@router.get("/feature-schemas/{schema_id}", response_model=FeatureSchemaOut)
def read_schema(db: Db, schema_id: uuid.UUID):
    schema = db.get(FeatureSchema, schema_id)
    if schema is None:
        raise NotFound("Feature schema", schema_id)
    return schema


@router.get("/preprocessing-configs", response_model=Page[ConfigOut])
def list_configs(db: Db, paging: Paging, name: NameFilter = None):
    model = PreprocessingConfigRecord
    stmt = select(model)
    if name:
        stmt = stmt.where(model.name == name)
    return paginate(db, stmt, paging, {"created_at": model.created_at, "name": model.name}, "created_at")


@router.post("/preprocessing-configs", status_code=201, response_model=ConfigOut)
def create_config(db: Db, body: ConfigIn, response: Response):
    record, created = schema_registry.register_config(db, body.name, body.config)
    db.commit()
    if not created:
        response.status_code = 200
    return record


def _split(db, split_id: uuid.UUID) -> DatasetSplit:
    split = db.get(DatasetSplit, split_id)
    if split is None:
        raise NotFound("Split", split_id)
    return split


@router.get("/splits/{split_id}", response_model=SplitOut)
def read_split(db: Db, split_id: uuid.UUID):
    return _split(db, split_id)


@router.post("/splits/{split_id}/verify", response_model=SplitVerification)
def verify(db: Db, split_id: uuid.UUID):
    """Re-checks file hashes, row uniqueness and separation of the stored split."""
    split = _split(db, split_id)
    file = db.get(StoredFile, split.manifest_file_id)
    manifest = storage.resolve(file.area, file.relative_path)
    if not manifest.is_file():
        raise AppError("file_missing", "The split manifest is missing from disk.", 410)
    result = verify_split(manifest.parent)
    hashes = {p.name: storage.sha256_file(p) for p in manifest.parent.iterdir() if p.name != manifest.name}
    result["checks"]["manifest_file_unchanged"] = storage.sha256_file(manifest) == file.sha256
    result["checks"]["data_files_unchanged"] = hashes == split.summary["file_sha256"]
    result["checks"]["recorded_content_matches"] = result["content_sha256"] == split.summary["content_sha256"]
    result["valid"] = all(result["checks"].values())
    return {"split_id": split_id, **result}
