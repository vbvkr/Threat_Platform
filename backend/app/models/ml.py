"""Training runs, the model registry, evaluations, deployments, predictions and explanations."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JsonB, Timestamp, utcnow
from app.models.datasets import StoredFile
from app.models.jobs import Job

MODEL_KINDS = ("classifier", "ensemble", "anomaly")
TARGETS = ("binary", "class", "label", "anomaly")
FEATURE_SETS = ("full", "capture")
SLOTS = ("flow-classifier", "capture-classifier", "flow-anomaly", "capture-anomaly")


class TrainingRun(Base):
    """One training request with its exact configuration. Status lives in the linked job."""

    __tablename__ = "training_runs"
    __table_args__ = (CheckConstraint(f"feature_set IN {FEATURE_SETS!r}", name="feature_set_valid"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), index=True)
    algorithm: Mapped[str] = mapped_column(String(40), index=True)
    target: Mapped[str] = mapped_column(String(16))
    feature_set: Mapped[str] = mapped_column(String(16))
    split_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_splits.id", ondelete="RESTRICT"), index=True)
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    config: Mapped[dict[str, Any]] = mapped_column(JsonB)
    # Validation metrics, cross-validation scores and measured resources; null until finished.
    result: Mapped[dict[str, Any] | None] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)

    job: Mapped[Job | None] = relationship(lazy="joined")
    model: Mapped["ModelVersion | None"] = relationship(back_populates="run", lazy="selectin")

    @property
    def status(self) -> str:
        return self.job.status if self.job else ("completed" if self.result else "unknown")

    @property
    def model_version_id(self) -> uuid.UUID | None:
        return self.model.id if self.model else None


class ModelVersion(Base):
    """An immutable trained artifact. `registered_at` is set when the user accepts the model."""

    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("name", "version"),
        CheckConstraint(f"kind IN {MODEL_KINDS!r}", name="kind_valid"),
        CheckConstraint(f"target IN {TARGETS!r}", name="target_valid"),
        CheckConstraint(f"feature_set IN {FEATURE_SETS!r}", name="feature_set_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[int]
    kind: Mapped[str] = mapped_column(String(16), index=True)
    algorithm: Mapped[str] = mapped_column(String(40))
    target: Mapped[str] = mapped_column(String(16))
    feature_set: Mapped[str] = mapped_column(String(16))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("training_runs.id", ondelete="RESTRICT"), unique=True
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="RESTRICT"), index=True
    )
    split_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dataset_splits.id", ondelete="RESTRICT"), index=True)
    feature_schema_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("feature_schemas.id", ondelete="RESTRICT"), index=True
    )
    artifact_file_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("stored_files.id", ondelete="RESTRICT"), unique=True
    )
    classes: Mapped[list[str]] = mapped_column(JsonB)
    label_mapping: Mapped[dict[str, str]] = mapped_column(JsonB)  # detailed label -> model class
    preprocessing: Mapped[dict[str, Any]] = mapped_column(JsonB)
    hyperparameters: Mapped[dict[str, Any]] = mapped_column(JsonB)
    training_config: Mapped[dict[str, Any]] = mapped_column(JsonB)
    details: Mapped[dict[str, Any]] = mapped_column(JsonB)  # library versions, calibration, resources, threshold
    trained_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    registered_at: Mapped[datetime | None] = mapped_column(Timestamp)

    run: Mapped[TrainingRun | None] = relationship(back_populates="model")
    artifact: Mapped[StoredFile] = relationship(lazy="joined")
    evaluations: Mapped[list["ModelEvaluation"]] = relationship(
        order_by="ModelEvaluation.created_at", lazy="selectin"
    )
    deployments: Mapped[list["ModelDeployment"]] = relationship(
        back_populates="model", order_by="ModelDeployment.activated_at", lazy="selectin"
    )

    @property
    def active_slots(self) -> list[str]:
        return [d.slot for d in self.deployments if d.deactivated_at is None]

    @property
    def deployment_status(self) -> str:
        if self.active_slots:
            return "active"
        if self.deployments:
            return "retired"
        return "registered" if self.registered_at else "candidate"


class ModelEvaluation(Base):
    """Measured results. The held-out test set is evaluated at most once per model version."""

    __tablename__ = "model_evaluations"
    __table_args__ = (
        CheckConstraint("subset IN ('validation', 'test', 'dataset')", name="subset_valid"),
        Index(
            "uq_model_evaluations_once", "model_version_id", "subset", unique=True,
            postgresql_where=text("subset IN ('validation', 'test')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True
    )
    subset: Mapped[str] = mapped_column(String(16))
    dataset_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True
    )
    # held_out, demonstration or external_labelled
    independence: Mapped[str] = mapped_column(String(24))
    metrics: Mapped[dict[str, Any]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class ModelDeployment(Base):
    """Activation history per slot. `previous_id` is what a rollback returns to."""

    __tablename__ = "model_deployments"
    __table_args__ = (
        CheckConstraint(f"slot IN {SLOTS!r}", name="slot_valid"),
        CheckConstraint("action IN ('activate', 'rollback')", name="action_valid"),
        Index("uq_model_deployments_active", "slot", unique=True, postgresql_where=text("deactivated_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slot: Mapped[str] = mapped_column(String(32))
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True
    )
    action: Mapped[str] = mapped_column(String(16))
    previous_id: Mapped[int | None] = mapped_column(ForeignKey("model_deployments.id", ondelete="SET NULL"))
    activated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    deactivated_at: Mapped[datetime | None] = mapped_column(Timestamp)

    model: Mapped[ModelVersion] = relationship(back_populates="deployments", lazy="joined")


class InferenceRun(Base):
    """One use of a model: a single record, a batch, a file, a capture or a monitoring session."""

    __tablename__ = "inference_runs"
    __table_args__ = (
        CheckConstraint(
            "source IN ('single', 'batch', 'dataset', 'capture', 'replay', 'live', 'reanalysis')", name="source_valid"
        ),
        CheckConstraint("status IN ('pending', 'running', 'completed', 'failed', 'cancelled')", name="status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error_message: Mapped[str | None]
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True
    )
    anomaly_model_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    dataset_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True
    )
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("monitoring_sessions.id", ondelete="CASCADE"), index=True
    )
    output_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stored_files.id", ondelete="SET NULL"), index=True)
    row_count: Mapped[int] = mapped_column(BigInteger, default=0)
    stored_rows: Mapped[int] = mapped_column(BigInteger, default=0)
    # Class counts, confidence histogram, latency, imputation counts and label evaluation.
    summary: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(Timestamp)

    model: Mapped[ModelVersion] = relationship(foreign_keys=[model_version_id], lazy="joined")


class Prediction(Base):
    """One stored prediction with the exact input values it was made from."""

    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("run_id", "row"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        Index("ix_predictions_model_created", "model_version_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inference_runs.id", ondelete="CASCADE"))
    model_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_versions.id", ondelete="RESTRICT"))
    row: Mapped[int] = mapped_column(BigInteger)
    flow_id: Mapped[int | None] = mapped_column(ForeignKey("network_flows.id", ondelete="CASCADE"), index=True)
    predicted: Mapped[str] = mapped_column(String(100), index=True)
    confidence: Mapped[float]
    probabilities: Mapped[dict[str, float]] = mapped_column(JsonB)
    features: Mapped[dict[str, Any]] = mapped_column(JsonB)  # raw values before preprocessing
    imputed_features: Mapped[list[str]] = mapped_column(JsonB, default=list)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)

    run: Mapped[InferenceRun] = relationship()


class PredictionFeedback(Base):
    """Analyst verdicts. These are the only labels available for unlabelled traffic."""

    __tablename__ = "prediction_feedback"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('false_positive', 'true_positive', 'false_negative', 'true_negative', 'unsure')",
            name="verdict_valid",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), index=True)
    verdict: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class Explanation(Base):
    """A cached explanation. `cache_key` covers the model, method, input and parameters."""

    __tablename__ = "explanations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    cache_key: Mapped[str] = mapped_column(String(64), unique=True)
    method: Mapped[str] = mapped_column(String(32), index=True)
    model_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("model_versions.id", ondelete="CASCADE"), index=True
    )
    feature_schema_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("feature_schemas.id", ondelete="RESTRICT"), index=True
    )
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), index=True)
    parameters: Mapped[dict[str, Any]] = mapped_column(JsonB)
    result: Mapped[dict[str, Any]] = mapped_column(JsonB)
    seconds: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class AnomalyResult(Base):
    """An anomaly score. It is never mixed with classifier probabilities."""

    __tablename__ = "anomaly_results"
    __table_args__ = (
        UniqueConstraint("run_id", "row"),
        Index("ix_anomaly_results_flagged_created", "is_anomaly", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    detector_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inference_runs.id", ondelete="CASCADE"))
    row: Mapped[int] = mapped_column(BigInteger)
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("predictions.id", ondelete="SET NULL"), index=True)
    flow_id: Mapped[int | None] = mapped_column(ForeignKey("network_flows.id", ondelete="CASCADE"), index=True)
    score: Mapped[float]
    threshold: Mapped[float]
    is_anomaly: Mapped[bool]
    features: Mapped[dict[str, Any]] = mapped_column(JsonB)
    observations: Mapped[list[dict[str, Any]]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)

    detector: Mapped[ModelVersion] = relationship(lazy="joined")
