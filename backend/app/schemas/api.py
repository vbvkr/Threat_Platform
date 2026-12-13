"""Request and response models of the /api/v1 endpoints."""

import uuid
from datetime import datetime
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.data.preprocessing import PreprocessingConfig

T = TypeVar("T")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class JobOut(Out):
    id: uuid.UUID
    type: str
    status: str
    dataset_id: uuid.UUID | None
    payload: dict[str, Any]
    result: dict[str, Any] | None
    progress_current: int | None
    progress_total: int | None
    progress_percent: float | None = Field(description="Null when progress cannot be measured")
    progress_message: str | None
    error_code: str | None
    error_message: str | None
    cancel_requested: bool
    attempts: int
    created_at: datetime
    started_at: datetime | None
    heartbeat_at: datetime | None
    completed_at: datetime | None


class FileOut(Out):
    original_filename: str
    format: str
    size_bytes: int
    sha256: str
    area: str
    relative_path: str


class VersionOut(Out):
    id: uuid.UUID
    version: int
    status: str
    status_message: str | None
    row_count: int | None = Field(description="Null until measured")
    column_count: int | None
    file: FileOut
    created_at: datetime


class DatasetOut(Out):
    id: uuid.UUID
    name: str
    kind: str
    description: str | None
    provenance: dict[str, Any]
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    current: VersionOut


class DatasetAccepted(BaseModel):
    dataset: DatasetOut
    job: JobOut


class DatasetRegister(In):
    relative_path: str = Field(min_length=1, max_length=400, description="Path inside the datasets folder")
    name: str = Field(min_length=1, max_length=200)


class SchemaView(BaseModel):
    dataset_id: uuid.UUID
    version: int
    types_final: bool = Field(description="False while CSV types have not been checked on every row")
    columns: list[dict[str, Any]]


class PreviewOut(BaseModel):
    dataset_id: uuid.UUID
    version: int
    offset: int
    limit: int
    row_count: int | None
    columns: list[str]
    types_final: bool
    rows: list[dict[str, Any]]


class ProfileOut(Out):
    id: uuid.UUID
    dataset_version_id: uuid.UUID
    job_id: uuid.UUID | None
    profiler_version: str
    profile: dict[str, Any]
    created_at: datetime


class SchemaColumnIn(In):
    name: str = Field(min_length=1, max_length=200)
    data_type: Literal["integer", "float", "string"]
    role: Literal["feature", "label"] = "feature"
    required: bool = True
    unit: str | None = Field(None, max_length=50)


class FeatureSchemaIn(In):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    description: str | None = Field(None, max_length=1000)
    columns: list[SchemaColumnIn] = Field(min_length=1, max_length=1000)


class SchemaColumnOut(Out):
    position: int
    name: str
    data_type: str
    role: str
    required: bool
    unit: str | None


class FeatureSchemaSummary(Out):
    id: uuid.UUID
    name: str
    version: int
    description: str | None
    content_hash: str
    created_at: datetime


class FeatureSchemaOut(FeatureSchemaSummary):
    preprocessing_requirements: dict[str, Any]
    columns: list[SchemaColumnOut]


class CompatibilityRequest(In):
    feature_schema_id: uuid.UUID


class CompatibilityOut(Out):
    id: uuid.UUID
    dataset_version_id: uuid.UUID
    feature_schema_id: uuid.UUID
    compatible: bool
    report: dict[str, Any]
    created_at: datetime


class ConfigIn(In):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    config: PreprocessingConfig


class ConfigOut(Out):
    id: uuid.UUID
    name: str
    version: int
    content_hash: str
    config: dict[str, Any]
    created_at: datetime


class SplitRequest(In):
    preprocessing_config_id: uuid.UUID


class SplitOut(Out):
    id: uuid.UUID
    dataset_version_id: uuid.UUID
    preprocessing_config_id: uuid.UUID
    feature_schema_id: uuid.UUID
    job_id: uuid.UUID | None
    seed: int
    strategy: str
    train_rows: int
    validation_rows: int
    test_rows: int
    summary: dict[str, Any]
    created_at: datetime


class SplitVerification(BaseModel):
    split_id: uuid.UUID
    valid: bool
    checks: dict[str, bool]
    content_sha256: str
