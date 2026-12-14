"""Request and response models of the security operations endpoints."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field

from app.schemas.api import FileOut, In, Out
from app.schemas.ml import FlowSummary, ModelSummary
from app.services.hunting import HuntQuery
from app.services.validation import Candidate, FlowSelection

Severity = Literal["info", "low", "medium", "high", "critical"]
DetectionSource = Literal["model", "anomaly", "flow_rule", "window_rule", "statistic", "behaviour"]
Origin = Literal["capture", "replay", "live"]
AlertStatus = Literal["new", "acknowledged", "investigating", "resolved", "false_positive"]
CaseStatus = Literal["open", "in_progress", "contained", "resolved", "closed"]
RunStatus = Literal["pending", "running", "completed", "failed", "cancelled"]
ShortName = Annotated[str, Field(min_length=1, max_length=120)]
LongText = Annotated[str, Field(max_length=20_000)]


# ---------------------------------------------------------------- rules

class RuleIn(In):
    name: ShortName
    description: LongText = ""
    severity: Severity
    definition: dict[str, Any] = Field(description="A flow or window rule; GET /rules/fields describes the format")
    change_note: str | None = Field(None, max_length=2000)


class RuleEdit(In):
    name: ShortName | None = None
    description: LongText | None = None
    severity: Severity | None = None
    definition: dict[str, Any] | None = None
    change_note: str | None = Field(None, max_length=2000)


class RuleStatusIn(In):
    status: Literal["enabled", "disabled", "archived"]


class RuleDefinitionIn(In):
    definition: dict[str, Any]


class RuleVersionOut(Out):
    id: uuid.UUID
    version: int
    description: str
    severity: str
    definition: dict[str, Any]
    content_hash: str
    change_note: str | None
    created_at: datetime


class RuleSummary(Out):
    id: uuid.UUID
    name: str
    kind: str
    status: str
    current_version: int
    current: RuleVersionOut
    created_at: datetime
    updated_at: datetime


class RuleOut(RuleSummary):
    versions: list[RuleVersionOut]


class TestSelection(FlowSelection):
    """Without captures and sessions, every original analysis and live session is used."""

    time_from: AwareDatetime | None = None
    time_to: AwareDatetime | None = None


class RuleTestIn(In):
    candidates: list[Candidate] = Field(min_length=1, max_length=5)
    selection: TestSelection = TestSelection()


class ExecutionOut(Out):
    id: int
    run_id: uuid.UUID
    rule_version_id: uuid.UUID | None
    flows_evaluated: int
    matches: int
    undetermined: int = Field(description="Flows for which a needed field was unavailable")
    seconds: float
    result: dict[str, Any]
    created_at: datetime


class DetectionRunSummary(Out):
    id: uuid.UUID
    origin: str
    status: str
    creates_alerts: bool
    capture_id: uuid.UUID | None
    session_id: uuid.UUID | None
    inference_run_id: uuid.UUID | None
    summary: dict[str, Any]
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class DetectionRunOut(DetectionRunSummary):
    configuration: dict[str, Any]
    executions: list[ExecutionOut]


class DetectionRunIn(In):
    capture_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None


# ---------------------------------------------------------------- detections and alerts

class DetectionSummary(Out):
    id: int
    source: str
    detection_type: str
    title: str
    severity: str
    severity_basis: str
    confidence: float | None = Field(description="Classifier confidence; null for every other source")
    score: float | None = Field(description="Anomaly score or first measured rule value; not a probability")
    threshold: float | None
    model_version_id: uuid.UUID | None
    rule_version_id: uuid.UUID | None
    builtin: str | None
    origin: str
    run_id: uuid.UUID
    capture_id: uuid.UUID | None
    session_id: uuid.UUID | None
    flow_id: int | None
    prediction_id: int | None
    anomaly_id: int | None
    src_ip: str | None
    dst_ip: str | None
    dst_port: int | None
    protocol: str | None
    occurred_at: datetime = Field(description="Time of the traffic")
    ended_at: datetime
    created_at: datetime = Field(description="Time of processing")


class DetectionOut(DetectionSummary):
    evidence: dict[str, Any]


class RuleReference(Out):
    rule_id: uuid.UUID
    name: str
    version: int
    content_hash: str
    definition: dict[str, Any]


class DetectionDetail(Out):
    detection: DetectionOut
    model: ModelSummary | None
    rule: RuleReference | None
    flows: list[FlowSummary] = Field(description="The flow, or up to 200 supporting flows")
    alert_id: uuid.UUID | None


class AlertOut(Out):
    id: uuid.UUID
    group_id: uuid.UUID
    title: str
    description: str
    severity: str
    status: str
    occurred_at: datetime
    resolution_note: str | None
    created_at: datetime
    updated_at: datetime
    detection: DetectionOut


class AlertStatusIn(In):
    status: Literal["acknowledged", "investigating", "resolved", "false_positive"]
    note: str | None = Field(None, max_length=2000, description="Required for resolved and false_positive")


class AlertsStatusIn(AlertStatusIn):
    alert_ids: list[uuid.UUID] = Field(min_length=1, max_length=1000)


class BulkResult(Out):
    updated: int
    status: str


class GroupOut(Out):
    id: uuid.UUID
    title: str
    source: str
    detection_type: str
    severity: str
    capture_id: uuid.UUID | None
    session_id: uuid.UUID | None
    src_ip: str | None
    dst_ip: str | None
    first_occurrence: datetime
    last_occurrence: datetime
    alert_count: int
    created_at: datetime


class GroupDetail(GroupOut):
    alerts_by_status: dict[str, int]
    related_groups: list[GroupOut] = Field(description="Same context and a shared address, close in time. Shown, never merged.")


class ActivityOut(Out):
    id: int
    category: str
    action: str
    title: str
    severity: str | None
    details: dict[str, Any]
    alert_id: uuid.UUID | None
    case_id: uuid.UUID | None
    rule_id: uuid.UUID | None
    created_at: datetime


# ---------------------------------------------------------------- hosts and hunting

class ObservationOut(Out):
    kind: str
    value: str
    source: str
    first_seen: datetime
    last_seen: datetime
    count: int


class HostOut(Out):
    id: int
    ip: str
    capture_id: uuid.UUID | None
    session_id: uuid.UUID | None
    first_seen: datetime
    last_seen: datetime
    flows_as_source: int
    flows_as_destination: int
    wire_bytes: int
    protocols: dict[str, int]
    observations: list[ObservationOut]


class HostDetail(HostOut):
    related: dict[str, Any]


class HuntIn(In):
    query: HuntQuery
    page: int = Field(1, ge=1, le=1_000_000)
    page_size: int = Field(25, ge=1, le=200)


class HuntExportIn(In):
    query: HuntQuery


class SavedSearchIn(In):
    name: ShortName
    description: LongText = ""
    query: HuntQuery


class SavedSearchOut(Out):
    id: uuid.UUID
    name: str
    description: str
    query: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class SearchExecutionOut(Out):
    id: int
    saved_search_id: uuid.UUID | None
    query: dict[str, Any]
    total: int
    milliseconds: float
    created_at: datetime


# ---------------------------------------------------------------- investigations and incidents

class InvestigationIn(In):
    title: str = Field(min_length=1, max_length=200)
    description: LongText = ""
    severity: Severity = "medium"
    owner: str | None = Field(None, max_length=120, description="Free text; there are no user accounts")
    alert_ids: list[uuid.UUID] = Field([], max_length=200)


class IncidentIn(InvestigationIn):
    investigation_ids: list[uuid.UUID] = Field([], max_length=50)


class CaseEdit(In):
    title: str | None = Field(None, min_length=1, max_length=200)
    description: LongText | None = None
    severity: Severity | None = None
    owner: str | None = Field(None, max_length=120)


class CaseStatusIn(In):
    status: CaseStatus
    resolution: LongText | None = Field(None, description="Required for resolved")


class NoteIn(In):
    text: str = Field(min_length=1, max_length=20_000)


class NoteOut(Out):
    id: int
    text: str
    created_at: datetime


class FindingIn(In):
    title: str = Field(min_length=1, max_length=200)
    description: LongText = ""
    severity: Severity
    verdict: Literal["confirmed_malicious", "suspicious", "benign", "inconclusive"]


class FindingOut(Out):
    id: int
    title: str
    description: str
    severity: str
    verdict: str
    created_at: datetime


class LinkIn(In):
    kind: Literal["alert", "flow", "host", "investigation"]
    id: uuid.UUID | int = Field(description="A number for flows and hosts, otherwise a UUID")


class LinkOut(Out):
    id: int
    kind: str
    alert_id: uuid.UUID | None
    flow_id: int | None
    host_id: int | None
    investigation_id: uuid.UUID | None
    snapshot: dict[str, Any] = Field(description="Facts kept from the time of linking; they survive deletion of the record")
    created_at: datetime


class EvidenceReferenceIn(In):
    kind: Literal["capture", "dataset", "validation", "reanalysis", "report", "explanation"]
    id: uuid.UUID = Field(description="For datasets: the dataset version")
    title: str | None = Field(None, max_length=200)
    description: LongText = ""


class EvidenceOut(Out):
    id: uuid.UUID
    kind: str
    title: str
    description: str
    reference_id: uuid.UUID | None
    sha256: str | None
    file: FileOut | None
    created_at: datetime


class CaseOut(Out):
    id: uuid.UUID
    reference: str
    kind: str
    title: str
    description: str
    severity: str
    status: str
    owner: str | None
    resolution: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class CaseDetail(CaseOut):
    allowed_statuses: list[str]
    notes: list[NoteOut]
    findings: list[FindingOut]
    links: list[LinkOut]
    evidence: list[EvidenceOut]
    incidents: list[CaseOut] = Field(description="Incidents that link this investigation")


# ---------------------------------------------------------------- validation, re-analysis, retention, reports

class ValidationSummary(Out):
    id: uuid.UUID
    name: str
    kind: str
    status: str
    error_message: str | None
    job_id: uuid.UUID | None
    model_version_id: uuid.UUID | None
    split_id: uuid.UUID | None
    capture_id: uuid.UUID | None
    session_id: uuid.UUID | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class ValidationOut(ValidationSummary):
    configuration: dict[str, Any]
    results: dict[str, Any] | None
    limitations: list[str]


class ValidationResultOut(Out):
    id: int
    candidate: str
    outcome: str
    correct_class: bool | None
    truth: str | None
    predicted: str | None
    confidence: float | None
    source_row: int | None
    flow_id: int | None
    details: dict[str, Any]


class ReanalysisIn(In):
    name: str | None = Field(None, min_length=1, max_length=200)
    capture_id: uuid.UUID | None = None
    dataset_version_id: uuid.UUID | None = None
    model_version_id: uuid.UUID | None = Field(None, description="Null uses the model of the baseline again")
    baseline_run_id: uuid.UUID | None = Field(None, description="Null uses the first completed run of the source")


class ReanalysisSummary(Out):
    id: uuid.UUID
    name: str
    status: str
    error_message: str | None
    job_id: uuid.UUID | None
    capture_id: uuid.UUID | None
    dataset_version_id: uuid.UUID | None
    source_sha256: str
    baseline_run_id: uuid.UUID
    run_id: uuid.UUID | None
    model_version_id: uuid.UUID
    feature_schema_id: uuid.UUID
    created_at: datetime
    completed_at: datetime | None


class ReanalysisOut(ReanalysisSummary):
    preprocessing: dict[str, Any]
    comparison: dict[str, Any] | None


class PolicyIn(In):
    enabled: bool
    keep_days: int = Field(ge=1, le=3650)
    action: Literal["delete", "archive"] = "archive"


class PolicyOut(Out):
    category: str
    enabled: bool
    keep_days: int
    action: str
    updated_at: datetime


class RetentionPreviewIn(In):
    categories: list[str] | None = Field(None, min_length=1, max_length=20)


class RetentionRunIn(RetentionPreviewIn):
    confirmation: str = Field(min_length=16, max_length=16, description="The code of the preview that you checked")


class RetentionRunOut(Out):
    id: uuid.UUID
    policies: list[dict[str, Any]]
    result: dict[str, Any]
    archive_file_id: uuid.UUID | None
    created_at: datetime


class ReportIn(In):
    kind: Literal["dataset_profile", "model_evaluation", "model_comparison", "capture", "session", "alerts", "investigation", "incident",
                  "validation", "reanalysis"]
    format: Literal["pdf", "csv"]
    record_id: uuid.UUID | None = None
    parameters: dict[str, Any] = Field({}, max_length=20)


class ReportOut(Out):
    id: uuid.UUID
    kind: str
    format: str
    title: str
    parameters: dict[str, Any]
    details: dict[str, Any]
    file: FileOut
    created_at: datetime
