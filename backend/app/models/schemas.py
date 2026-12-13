"""Versioned feature schemas, preprocessing configurations and compatibility checks."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JsonB, Timestamp, utcnow


class FeatureSchema(Base):
    """An ordered, immutable set of columns. A change creates a new version."""

    __tablename__ = "feature_schemas"
    __table_args__ = (UniqueConstraint("name", "version"), UniqueConstraint("name", "content_hash"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int]
    description: Mapped[str | None]
    content_hash: Mapped[str] = mapped_column(String(64))
    # What a caller must apply before using the columns, e.g. imputation rules.
    preprocessing_requirements: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)

    columns: Mapped[list["FeatureSchemaColumn"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="FeatureSchemaColumn.position",
        lazy="selectin",
    )


class FeatureSchemaColumn(Base):
    __tablename__ = "feature_schema_columns"
    __table_args__ = (
        UniqueConstraint("schema_id", "name"),
        UniqueConstraint("schema_id", "position"),
        CheckConstraint("role IN ('feature', 'label')", name="role_valid"),
        CheckConstraint("data_type IN ('integer', 'float', 'string')", name="data_type_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    schema_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("feature_schemas.id", ondelete="CASCADE"))
    position: Mapped[int]
    name: Mapped[str] = mapped_column(String(200))
    data_type: Mapped[str] = mapped_column(String(16))
    role: Mapped[str] = mapped_column(String(16), default="feature")
    required: Mapped[bool] = mapped_column(default=True)
    unit: Mapped[str | None] = mapped_column(String(50))


class PreprocessingConfigRecord(Base):
    __tablename__ = "preprocessing_configs"
    __table_args__ = (UniqueConstraint("name", "version"), UniqueConstraint("name", "content_hash"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int]
    content_hash: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict[str, Any]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class CompatibilityCheck(Base):
    __tablename__ = "compatibility_checks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True
    )
    feature_schema_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("feature_schemas.id", ondelete="CASCADE"), index=True
    )
    compatible: Mapped[bool]
    report: Mapped[dict[str, Any]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
