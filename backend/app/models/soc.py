"""Security operations: rules, detections, alerts, hosts, cases, validation, re-analysis and retention."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JsonB, Timestamp, utcnow
from app.models.datasets import StoredFile
from app.models.ml import ModelVersion

SEVERITIES = ("info", "low", "medium", "high", "critical")
RULE_KINDS = ("flow", "window")
RULE_STATUSES = ("draft", "enabled", "disabled", "archived")
SOURCES = ("model", "anomaly", "flow_rule", "window_rule", "statistic", "behaviour")
ORIGINS = ("capture", "replay", "live")
ALERT_STATUSES = ("new", "acknowledged", "investigating", "resolved", "false_positive")
CASE_KINDS = ("investigation", "incident")
CASE_STATUSES = ("open", "in_progress", "contained", "resolved", "closed")
RUN_STATUSES = ("pending", "running", "completed", "failed", "cancelled")


def _in(column: str, values: tuple, name: str) -> CheckConstraint:
    return CheckConstraint(f"{column} IN {values!r}", name=name)


class DetectionRule(Base):
    """The identity and state of a rule. What it matches is in its immutable versions."""

    __tablename__ = "detection_rules"
    __table_args__ = (_in("kind", RULE_KINDS, "kind_valid"), _in("status", RULE_STATUSES, "status_valid"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    current_version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)

    versions: Mapped[list["DetectionRuleVersion"]] = relationship(
        back_populates="rule", order_by="DetectionRuleVersion.version", lazy="selectin",
        cascade="all, delete-orphan", passive_deletes=True,
    )

    @property
    def current(self) -> "DetectionRuleVersion":
        return next(v for v in self.versions if v.version == self.current_version)


class DetectionRuleVersion(Base):
    __tablename__ = "detection_rule_versions"
    __table_args__ = (UniqueConstraint("rule_id", "version"), _in("severity", SEVERITIES, "severity_valid"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("detection_rules.id", ondelete="CASCADE"))
    version: Mapped[int]
    description: Mapped[str] = mapped_column(default="")
    severity: Mapped[str] = mapped_column(String(16))
    definition: Mapped[dict[str, Any]] = mapped_column(JsonB)
    content_hash: Mapped[str] = mapped_column(String(64))
    change_note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)

    rule: Mapped[DetectionRule] = relationship(back_populates="versions")


class DetectionRun(Base):
    """One pass of the engine over a capture, a replay or a live session, or one rule test."""

    __tablename__ = "detection_runs"
    __table_args__ = (
        _in("origin", (*ORIGINS, "rule_test"), "origin_valid"), _in("status", RUN_STATUSES, "status_valid"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    origin: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="running")
    creates_alerts: Mapped[bool] = mapped_column(default=False)
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("monitoring_sessions.id", ondelete="CASCADE"), index=True)
    inference_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("inference_runs.id", ondelete="SET NULL"), index=True)
    configuration: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)  # policy, models and rule versions
    summary: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    error_message: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(Timestamp)

    executions: Mapped[list["RuleExecution"]] = relationship(lazy="selectin", order_by="RuleExecution.id")


class RuleExecution(Base):
    """What one rule version did in one run, including flows it could not decide."""

    __tablename__ = "rule_executions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("detection_runs.id", ondelete="CASCADE"), index=True)
    # Null for an unsaved draft, whose definition is then part of the result.
    rule_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("detection_rule_versions.id", ondelete="CASCADE"), index=True
    )
    flows_evaluated: Mapped[int] = mapped_column(BigInteger, default=0)
    matches: Mapped[int] = mapped_column(BigInteger, default=0)
    undetermined: Mapped[int] = mapped_column(BigInteger, default=0)  # a needed field was unavailable
    seconds: Mapped[float] = mapped_column(default=0.0)
    result: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class DetectionEvent(Base):
    """One detection by exactly one source. `fingerprint` makes repeated processing idempotent."""

    __tablename__ = "detection_events"
    __table_args__ = (
        _in("source", SOURCES, "source_valid"), _in("origin", ORIGINS, "origin_valid"),
        _in("severity", SEVERITIES, "severity_valid"),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        CheckConstraint(
            "(source <> 'model' OR model_version_id IS NOT NULL) AND (source <> 'anomaly' OR model_version_id IS NOT NULL) "
            "AND (source NOT IN ('flow_rule', 'window_rule') OR rule_version_id IS NOT NULL) "
            "AND (source NOT IN ('statistic', 'behaviour') OR builtin IS NOT NULL)", name="names_its_detector",
        ),
        Index("ix_detection_events_occurred", "occurred_at", "id"),
        Index("ix_detection_events_type", "source", "detection_type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("detection_runs.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(16))
    detection_type: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(16), index=True)
    severity_basis: Mapped[str]
    confidence: Mapped[float | None]  # classifier probability only
    score: Mapped[float | None]  # anomaly score or the first measured rule value; never a probability
    threshold: Mapped[float | None]
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True)
    rule_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("detection_rule_versions.id", ondelete="RESTRICT"), index=True
    )
    builtin: Mapped[str | None] = mapped_column(String(64))  # name@version of a built-in check
    origin: Mapped[str] = mapped_column(String(16), index=True)
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("monitoring_sessions.id", ondelete="CASCADE"), index=True)
    flow_id: Mapped[int | None] = mapped_column(ForeignKey("network_flows.id", ondelete="SET NULL"), index=True)
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("predictions.id", ondelete="SET NULL"), index=True)
    anomaly_id: Mapped[int | None] = mapped_column(ForeignKey("anomaly_results.id", ondelete="SET NULL"), index=True)
    src_ip: Mapped[str | None] = mapped_column(INET, index=True)
    dst_ip: Mapped[str | None] = mapped_column(INET, index=True)
    dst_port: Mapped[int | None]
    protocol: Mapped[str | None] = mapped_column(String(16))
    occurred_at: Mapped[datetime] = mapped_column(Timestamp)  # traffic time
    ended_at: Mapped[datetime] = mapped_column(Timestamp)
    evidence: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)  # processing time


class DetectionFlow(Base):
    """Flows that support a detection over several flows. Long lists are cut; evidence holds the real count."""

    __tablename__ = "detection_flows"

    detection_id: Mapped[int] = mapped_column(ForeignKey("detection_events.id", ondelete="CASCADE"), primary_key=True)
    flow_id: Mapped[int] = mapped_column(ForeignKey("network_flows.id", ondelete="CASCADE"), primary_key=True, index=True)


class AlertGroup(Base):
    """Related alerts: same context, detector, detection type, source and destination, close in time."""

    __tablename__ = "alert_groups"
    __table_args__ = (
        _in("severity", SEVERITIES, "severity_valid"),
        Index("ix_alert_groups_key", "correlation_key", "last_occurrence"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    correlation_key: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(16))
    detection_type: Mapped[str] = mapped_column(String(120))
    severity: Mapped[str] = mapped_column(String(16))
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("monitoring_sessions.id", ondelete="CASCADE"), index=True)
    src_ip: Mapped[str | None] = mapped_column(INET, index=True)
    dst_ip: Mapped[str | None] = mapped_column(INET, index=True)
    first_occurrence: Mapped[datetime] = mapped_column(Timestamp)
    last_occurrence: Mapped[datetime] = mapped_column(Timestamp, index=True)
    alert_count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class Alert(Base):
    """A detection that asks for attention. One detection has at most one alert."""

    __tablename__ = "alerts"
    __table_args__ = (
        _in("status", ALERT_STATUSES, "status_valid"), _in("severity", SEVERITIES, "severity_valid"),
        Index("ix_alerts_status_occurred", "status", "occurred_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    detection_id: Mapped[int] = mapped_column(ForeignKey("detection_events.id", ondelete="CASCADE"), unique=True)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("alert_groups.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str]
    severity: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="new")
    occurred_at: Mapped[datetime] = mapped_column(Timestamp, index=True)
    resolution_note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)

    detection: Mapped[DetectionEvent] = relationship(lazy="joined")


class Host(Base):
    """An address observed in one capture or live session. The same address elsewhere may be another machine."""

    __tablename__ = "hosts"
    __table_args__ = (
        CheckConstraint("(capture_id IS NULL) <> (session_id IS NULL)", name="one_context"),
        UniqueConstraint("capture_id", "ip"), UniqueConstraint("session_id", "ip"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ip: Mapped[str] = mapped_column(INET, index=True)
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"))
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("monitoring_sessions.id", ondelete="CASCADE"))
    first_seen: Mapped[datetime] = mapped_column(Timestamp)
    last_seen: Mapped[datetime] = mapped_column(Timestamp, index=True)
    flows_as_source: Mapped[int] = mapped_column(BigInteger, default=0)
    flows_as_destination: Mapped[int] = mapped_column(BigInteger, default=0)
    wire_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    protocols: Mapped[dict[str, int]] = mapped_column(JsonB, default=dict)

    observations: Mapped[list["HostObservation"]] = relationship(lazy="selectin", order_by="HostObservation.id")


class HostObservation(Base):
    """A MAC address or name seen in packets for a host, with the protocol that showed it."""

    __tablename__ = "host_observations"
    __table_args__ = (_in("kind", ("mac", "hostname"), "kind_valid"), UniqueConstraint("host_id", "kind", "value", "source"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    host_id: Mapped[int] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    value: Mapped[str] = mapped_column(String(255), index=True)
    source: Mapped[str] = mapped_column(String(24))
    first_seen: Mapped[datetime] = mapped_column(Timestamp)
    last_seen: Mapped[datetime] = mapped_column(Timestamp)
    count: Mapped[int] = mapped_column(BigInteger, default=1)


class Case(Base):
    """An investigation or an incident. Both share notes, findings, evidence and links."""

    __tablename__ = "cases"
    __table_args__ = (
        _in("kind", CASE_KINDS, "kind_valid"), _in("status", CASE_STATUSES, "status_valid"),
        _in("severity", SEVERITIES, "severity_valid"),
        CheckConstraint("kind = 'incident' OR status <> 'contained'", name="contained_is_for_incidents"),
        CheckConstraint("status NOT IN ('resolved', 'closed') OR resolution IS NOT NULL", name="resolution_given"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Identity(), unique=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(default="")
    severity: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    owner: Mapped[str | None] = mapped_column(String(120))  # descriptive text, not a user account
    resolution: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(Timestamp)

    @property
    def reference(self) -> str:
        return f"{'INV' if self.kind == 'investigation' else 'INC'}-{self.number:04d}"


class CaseNote(Base):
    __tablename__ = "case_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    text: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class CaseFinding(Base):
    """An analyst's conclusion, kept apart from everything a detector reports."""

    __tablename__ = "case_findings"
    __table_args__ = (
        _in("severity", SEVERITIES, "severity_valid"),
        _in("verdict", ("confirmed_malicious", "suspicious", "benign", "inconclusive"), "verdict_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(default="")
    severity: Mapped[str] = mapped_column(String(16))
    verdict: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class CaseEvidence(Base):
    """A read-only evidence file, or a reference to a stored record with the hash it had when it was added."""

    __tablename__ = "case_evidence"
    __table_args__ = (
        _in("kind", ("file", "capture", "dataset", "validation", "reanalysis", "report", "explanation"), "kind_valid"),
        CheckConstraint("(kind = 'file') = (file_id IS NOT NULL)", name="file_has_file"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(default="")
    file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stored_files.id", ondelete="RESTRICT"), unique=True)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)

    file: Mapped[StoredFile | None] = relationship(lazy="joined")


class CaseLink(Base):
    """A related alert, flow, host or investigation. The snapshot survives deletion of the record."""

    __tablename__ = "case_links"
    __table_args__ = (
        _in("kind", ("alert", "flow", "host", "investigation"), "kind_valid"),
        CheckConstraint("num_nonnulls(alert_id, flow_id, host_id, investigation_id) <= 1", name="one_target"),
        UniqueConstraint("case_id", "alert_id"), UniqueConstraint("case_id", "flow_id"),
        UniqueConstraint("case_id", "host_id"), UniqueConstraint("case_id", "investigation_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    alert_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), index=True)
    flow_id: Mapped[int | None] = mapped_column(ForeignKey("network_flows.id", ondelete="SET NULL"), index=True)
    host_id: Mapped[int | None] = mapped_column(ForeignKey("hosts.id", ondelete="SET NULL"), index=True)
    investigation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="SET NULL"), index=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class ActivityEvent(Base):
    """A recorded change by the analyst: the history of alerts, rules, investigations and incidents."""

    __tablename__ = "activity_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    category: Mapped[str] = mapped_column(String(24), index=True)  # alert, rule, investigation, incident, retention
    action: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str | None] = mapped_column(String(16))
    details: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    alert_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), index=True)
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("detection_rules.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)


class SavedSearch(Base):
    __tablename__ = "saved_searches"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(default="")
    query: Mapped[dict[str, Any]] = mapped_column(JsonB)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class SearchExecution(Base):
    __tablename__ = "search_executions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    saved_search_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("saved_searches.id", ondelete="SET NULL"), index=True)
    query: Mapped[dict[str, Any]] = mapped_column(JsonB)
    total: Mapped[int] = mapped_column(BigInteger)
    milliseconds: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)


class ValidationRun(Base):
    """A test in the Validation Lab. Its results never count as operational traffic."""

    __tablename__ = "validation_runs"
    __table_args__ = (_in("kind", ("dataset", "replay", "rules"), "kind_valid"), _in("status", RUN_STATUSES, "status_valid"))

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error_message: Mapped[str | None]
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True)
    split_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dataset_splits.id", ondelete="RESTRICT"), index=True)
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("monitoring_sessions.id", ondelete="SET NULL"), index=True)
    configuration: Mapped[dict[str, Any]] = mapped_column(JsonB)
    results: Mapped[dict[str, Any] | None] = mapped_column(JsonB)
    limitations: Mapped[list[str]] = mapped_column(JsonB, default=list)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(Timestamp)
    completed_at: Mapped[datetime | None] = mapped_column(Timestamp)


class ValidationResult(Base):
    """One checked record. Mistakes are kept first; correct results are only sampled."""

    __tablename__ = "validation_results"
    __table_args__ = (
        _in("outcome", ("true_positive", "false_positive", "true_negative", "false_negative", "unlabelled"), "outcome_valid"),
        Index("ix_validation_results_run", "run_id", "candidate", "outcome"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("validation_runs.id", ondelete="CASCADE"))
    candidate: Mapped[str] = mapped_column(String(160))  # the model or rule version that was tested
    outcome: Mapped[str] = mapped_column(String(16))
    correct_class: Mapped[bool | None]
    truth: Mapped[str | None] = mapped_column(String(100))
    predicted: Mapped[str | None] = mapped_column(String(160))
    confidence: Mapped[float | None]
    source_row: Mapped[int | None] = mapped_column(BigInteger)  # row of CIC-IDS-Collection
    flow_id: Mapped[int | None] = mapped_column(ForeignKey("network_flows.id", ondelete="SET NULL"), index=True)
    details: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)


class HistoricalAnalysis(Base):
    """A stored source scored again, compared with an earlier run. Earlier results are never changed."""

    __tablename__ = "historical_analyses"
    __table_args__ = (
        _in("status", RUN_STATUSES, "status_valid"),
        CheckConstraint("(capture_id IS NULL) <> (dataset_version_id IS NULL)", name="one_source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    error_message: Mapped[str | None]
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="SET NULL"), index=True)
    capture_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("captures.id", ondelete="CASCADE"), index=True)
    dataset_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dataset_versions.id", ondelete="CASCADE"), index=True)
    source_sha256: Mapped[str] = mapped_column(String(64))
    baseline_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("inference_runs.id", ondelete="CASCADE"), index=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("inference_runs.id", ondelete="SET NULL"), index=True)
    model_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("model_versions.id", ondelete="RESTRICT"), index=True)
    feature_schema_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("feature_schemas.id", ondelete="RESTRICT"), index=True)
    preprocessing: Mapped[dict[str, Any]] = mapped_column(JsonB)
    comparison: Mapped[dict[str, Any] | None] = mapped_column(JsonB)
    changes_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stored_files.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(Timestamp)

    model: Mapped[ModelVersion] = relationship(lazy="joined")


class RetentionPolicy(Base):
    """How long one category is kept. Disabled policies never select anything."""

    __tablename__ = "retention_policies"
    __table_args__ = (
        _in("action", ("delete", "archive"), "action_valid"), CheckConstraint("keep_days >= 1", name="keep_days_positive"),
    )

    category: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    keep_days: Mapped[int]
    action: Mapped[str] = mapped_column(String(16), default="archive")
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class RetentionRun(Base):
    __tablename__ = "retention_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    policies: Mapped[list[dict[str, Any]]] = mapped_column(JsonB)
    result: Mapped[dict[str, Any]] = mapped_column(JsonB)
    archive_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("stored_files.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (_in("format", ("pdf", "csv"), "format_valid"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    format: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(String(300))
    parameters: Mapped[dict[str, Any]] = mapped_column(JsonB)
    details: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)  # model and rule versions, row counts
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stored_files.id", ondelete="RESTRICT"), unique=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, index=True)

    file: Mapped[StoredFile] = relationship(lazy="joined")


# Keeps window evaluation and listing within one context fast.
Index("ix_detection_events_context", DetectionEvent.capture_id, DetectionEvent.session_id, DetectionEvent.occurred_at)
__all__ = [n for n, v in list(globals().items()) if isinstance(v, type) and issubclass(v, Base) and v.__module__ == __name__]
