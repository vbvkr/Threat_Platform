"""Request and response models of the machine learning and network endpoints."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import Field, field_validator

from app.schemas.api import FileOut, In, JobOut, Out


class TrainingRunSummary(Out):
    id: uuid.UUID
    name: str
    algorithm: str
    target: str
    feature_set: str
    split_id: uuid.UUID
    job_id: uuid.UUID | None
    status: str
    model_version_id: uuid.UUID | None
    created_at: datetime


class TrainingRunOut(TrainingRunSummary):
    config: dict[str, Any]
    result: dict[str, Any] | None = Field(description="Validation metrics and measured resources; null until finished")
    job: JobOut | None


class LogOut(Out):
    job_id: uuid.UUID
    size_bytes: int
    truncated: bool = Field(description="True when only the end of the log is returned")
    text: str


class EvaluationSummary(Out):
    id: uuid.UUID
    subset: str
    independence: str
    dataset_version_id: uuid.UUID | None
    created_at: datetime


class EvaluationOut(EvaluationSummary):
    model_version_id: uuid.UUID
    metrics: dict[str, Any]


class ModelSummary(Out):
    id: uuid.UUID
    name: str
    version: int
    kind: str
    algorithm: str
    target: str
    feature_set: str
    split_id: uuid.UUID
    deployment_status: str = Field(description="candidate, registered, active or retired")
    active_slots: list[str]
    trained_at: datetime
    registered_at: datetime | None


class ModelOut(ModelSummary):
    run_id: uuid.UUID | None
    dataset_version_id: uuid.UUID
    feature_schema_id: uuid.UUID
    classes: list[str]
    label_mapping: dict[str, str]
    preprocessing: dict[str, Any]
    hyperparameters: dict[str, Any]
    training_config: dict[str, Any]
    details: dict[str, Any]
    artifact: FileOut
    evaluations: list[EvaluationSummary]


class DeploymentOut(Out):
    id: int
    slot: str
    action: str
    activated_at: datetime
    deactivated_at: datetime | None
    model: ModelSummary


class RecordIn(In):
    features: dict[str, float | None] = Field(min_length=1, max_length=600)
    model_version_id: uuid.UUID | None = Field(None, description="Defaults to the active flow classifier")
    anomaly: bool = Field(False, description="Also score with the active anomaly detector")


class BatchIn(In):
    records: list[dict[str, float | None]] = Field(min_length=1, max_length=1000)
    model_version_id: uuid.UUID | None = None
    anomaly: bool = False


class DatasetRunIn(In):
    dataset_id: uuid.UUID
    version: int | None = Field(None, ge=1)
    model_version_id: uuid.UUID | None = None
    anomaly: bool = False
    label_column: str | None = Field(None, max_length=200, description="Found automatically when it has the dataset's name")


class InferenceRunOut(Out):
    id: uuid.UUID
    source: str
    status: str
    error_message: str | None
    model_version_id: uuid.UUID
    anomaly_model_id: uuid.UUID | None
    job_id: uuid.UUID | None
    dataset_version_id: uuid.UUID | None
    capture_id: uuid.UUID | None
    session_id: uuid.UUID | None
    row_count: int
    stored_rows: int = Field(description="Rows saved as prediction records; file runs keep every row in their output file")
    summary: dict[str, Any]
    created_at: datetime
    completed_at: datetime | None


class PredictionSummary(Out):
    id: int
    run_id: uuid.UUID
    model_version_id: uuid.UUID
    row: int
    flow_id: int | None
    predicted: str
    confidence: float
    created_at: datetime


class PredictionOut(PredictionSummary):
    probabilities: dict[str, float]
    features: dict[str, float | None]
    imputed_features: list[str]


class PredictionsOut(Out):
    run: InferenceRunOut
    predictions: list[PredictionOut]


class FeedbackIn(In):
    verdict: Literal["false_positive", "true_positive", "false_negative", "true_negative", "unsure"]
    note: str | None = Field(None, max_length=2000)


class FeedbackOut(FeedbackIn, Out):
    id: int
    prediction_id: int
    created_at: datetime


class ExplanationSummary(Out):
    id: uuid.UUID
    method: str
    model_version_id: uuid.UUID
    feature_schema_id: uuid.UUID
    prediction_id: int | None
    parameters: dict[str, Any]
    seconds: float
    created_at: datetime


class ExplanationOut(ExplanationSummary):
    result: dict[str, Any]


class LocalExplanationIn(In):
    prediction_id: int = Field(ge=1)
    method: Literal["shap", "lime"] = "shap"
    top: int = Field(15, ge=1, le=60, description="Contributions per class")


class ModelExplanationIn(In):
    model_version_id: uuid.UUID
    method: Literal["shap_global", "permutation", "interactions", "disagreement"]


class AnomalySummary(Out):
    id: int
    detector_id: uuid.UUID
    run_id: uuid.UUID
    row: int
    prediction_id: int | None
    flow_id: int | None
    score: float
    threshold: float
    is_anomaly: bool
    observations: list[dict[str, Any]]
    created_at: datetime


class AnomalyOut(AnomalySummary):
    features: dict[str, float | None]


class CaptureOut(Out):
    id: uuid.UUID
    name: str
    status: str
    status_message: str | None
    packet_count: int | None
    flow_count: int | None
    first_packet_at: datetime | None
    last_packet_at: datetime | None
    file: FileOut
    created_at: datetime


class CaptureDetail(CaptureOut):
    details: dict[str, Any]


class CaptureAccepted(Out):
    capture: CaptureOut
    job: JobOut


class FlowSummary(Out):
    id: int
    capture_id: uuid.UUID | None
    session_id: uuid.UUID | None
    src_ip: str
    dst_ip: str
    src_port: int | None
    dst_port: int | None
    protocol: str
    started_at: datetime
    ended_at: datetime
    duration_us: int
    fwd_packets: int
    bwd_packets: int
    fwd_bytes: int
    bwd_bytes: int
    wire_bytes: int
    termination: str
    complete: bool
    not_scored_reason: str | None

    @field_validator("src_ip", "dst_ip", mode="before")
    @classmethod
    def plain_address(cls, value):
        return str(value).split("/")[0]


class FlowListItem(FlowSummary):
    """A flow with the outcome of its original analysis. Null means that the flow was not scored."""

    predicted: str | None = None
    confidence: float | None = None
    is_anomaly: bool | None = None


class ReplayIn(In):
    capture_id: uuid.UUID
    speed: float | None = Field(None, gt=0, le=1000, description="1 keeps the original timing; null is as fast as possible")


class LiveIn(In):
    interface: str = Field(min_length=1, max_length=200)
    authorised: Literal[True] = Field(description="Confirms that you may inspect this network")
    idle_timeout_seconds: int = Field(120, ge=10, le=120, description="Flows closed earlier than 120 s are not scored")
    max_seconds: int = Field(3600, ge=5, le=86_400)


class SessionOut(Out):
    id: uuid.UUID
    kind: str
    status: str
    interface: str | None
    capture_id: uuid.UUID | None
    job_id: uuid.UUID | None
    settings: dict[str, Any]
    statistics: dict[str, Any]
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
