"""Datasets, their versions, stored files, profiles and reproducible splits."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JsonB, Timestamp, utcnow


class StoredFile(Base):
    """A file on local disk: storage area + relative path, never an absolute path."""

    __tablename__ = "stored_files"
    __table_args__ = (
        UniqueConstraint("area", "relative_path"),
        CheckConstraint("size_bytes >= 0", name="size_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    area: Mapped[str] = mapped_column(String(32))
    relative_path: Mapped[str]
    original_filename: Mapped[str]
    format: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class Dataset(Base):
    __tablename__ = "datasets"
    __table_args__ = (
        CheckConstraint("kind IN ('primary', 'uploaded', 'registered')", name="kind_valid"),
        # CIC-IDS-Collection is the only primary training dataset.
        Index("uq_datasets_single_primary", "kind", unique=True, postgresql_where=text("kind = 'primary'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), index=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    description: Mapped[str | None]
    provenance: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    archived_at: Mapped[datetime | None] = mapped_column(Timestamp)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)

    versions: Mapped[list["DatasetVersion"]] = relationship(
        back_populates="dataset",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DatasetVersion.version",
        lazy="selectin",
    )

    @property
    def current(self) -> "DatasetVersion":
        return self.versions[-1]


class DatasetVersion(Base):
    """An immutable file state of a dataset. Counts stay null until a job measures them."""

    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "version"),
        CheckConstraint("status IN ('pending', 'processing', 'ready', 'failed')", name="status_valid"),
        CheckConstraint("version >= 1", name="version_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    version: Mapped[int]
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stored_files.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    status_message: Mapped[str | None]
    row_count: Mapped[int | None] = mapped_column(BigInteger)
    column_count: Mapped[int | None]
    # [{name, source_name, type}] in file order. CSV types are null until profiled.
    columns: Mapped[list[dict[str, Any]]] = mapped_column(JsonB, default=list)
    read_options: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)

    dataset: Mapped[Dataset] = relationship(back_populates="versions")
    file: Mapped[StoredFile] = relationship(lazy="joined")


class DatasetProfile(Base):
    __tablename__ = "dataset_profiles"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    profiler_version: Mapped[str] = mapped_column(String(16))
    profile: Mapped[dict[str, Any]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class DatasetSplit(Base):
    """An immutable split: the manifest hash identifies exactly which rows were used."""

    __tablename__ = "dataset_splits"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # RESTRICT: a dataset version referenced by a split cannot be deleted.
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="RESTRICT"), index=True
    )
    preprocessing_config_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("preprocessing_configs.id", ondelete="RESTRICT"), index=True
    )
    feature_schema_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("feature_schemas.id", ondelete="RESTRICT"), index=True
    )
    manifest_file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stored_files.id", ondelete="RESTRICT"), unique=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    seed: Mapped[int] = mapped_column(BigInteger)
    strategy: Mapped[str] = mapped_column(String(64))
    train_rows: Mapped[int] = mapped_column(BigInteger)
    validation_rows: Mapped[int] = mapped_column(BigInteger)
    test_rows: Mapped[int] = mapped_column(BigInteger)
    summary: Mapped[dict[str, Any]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
