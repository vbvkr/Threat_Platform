"""PDF and CSV reports built from stored records.

Each builder collects facts from the database into a Document. One renderer turns a Document into PDF, another
writes its main table as CSV, so both formats always show the same numbers.
"""

import csv
import io
import os
import stat
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.models import (
    ActivityEvent,
    Alert,
    Capture,
    CaseEvidence,
    CaseFinding,
    CaseLink,
    CaseNote,
    DatasetVersion,
    DetectionEvent,
    DetectionRuleVersion,
    DetectionRun,
    Explanation,
    Host,
    ModelVersion,
    NetworkFlow,
    Report,
    StoredFile,
)
from app.network.compatibility import LIMITATIONS as CAPTURE_LIMITATIONS
from app.services import alerts as alert_service
from app.services import cases, datasets, monitoring, reanalysis, registry, validation

PDF_ROWS, CSV_ROWS = 200, 100_000
D = DetectionEvent
PREDICTION_LIMIT = "Model predictions are leads to check. They are not confirmed attacks and say nothing about intent."


@dataclass
class Table:
    title: str
    columns: list[str]
    rows: list[list[Any]]
    total: int | None = None  # records that exist, when `rows` is only a part
    note: str | None = None


@dataclass
class Document:
    title: str
    facts: list[tuple[str, Any]]
    tables: list[Table] = field(default_factory=list)
    texts: list[tuple[str, str]] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    main: Table | None = None  # the complete table of the CSV file
    references: dict[str, Any] = field(default_factory=dict)  # model and rule versions, hashes


# ---------------------------------------------------------------- shared parts

def _model_name(model: ModelVersion | None) -> str | None:
    return f"{model.name} v{model.version}" if model else None


def _file_facts(file: StoredFile) -> list[tuple[str, Any]]:
    return [("File", file.original_filename), ("File size in bytes", file.size_bytes), ("SHA-256", file.sha256)]


def _pairs(title: str, values: dict[str, Any], columns: tuple[str, str], note: str | None = None) -> Table:
    # Stored JSON objects have no order of their own, so the largest value comes first here.
    return Table(title, list(columns), [list(i) for i in sorted(values.items(), key=lambda i: (-i[1], i[0]))], note=note)


def _versions_used(session: Session, condition) -> dict[str, Any]:
    """Every model and rule version behind the selected detections."""
    models = session.scalars(select(ModelVersion).where(ModelVersion.id.in_(select(D.model_version_id).where(condition)))).all()
    rules = session.scalars(select(DetectionRuleVersion).where(DetectionRuleVersion.id.in_(select(D.rule_version_id).where(condition)))).all()
    builtin = session.scalars(select(D.builtin).where(condition, D.builtin.is_not(None)).distinct().order_by(D.builtin)).all()
    return {
        "models": [{"id": str(m.id), "name": _model_name(m), "artifact_sha256": m.artifact.sha256} for m in models],
        "rules": [{"rule_version_id": str(r.id), "name": f"{r.rule.name} v{r.version}", "content_hash": r.content_hash} for r in rules],
        "builtin_checks": list(builtin),
    }


def _versions_table(references: dict[str, Any]) -> Table:
    rows = [["model", m["name"], m["artifact_sha256"]] for m in references["models"]]
    rows += [["rule", r["name"], r["content_hash"]] for r in references["rules"]]
    rows += [["built-in check", b, ""] for b in references["builtin_checks"]]
    return Table("Detectors used", ["Kind", "Version", "SHA-256"], rows)


ALERT_COLUMNS = ["Time (UTC)", "Severity", "Status", "Source", "Type", "Title", "Source address", "Destination address", "Port", "Confidence",
                 "Measured value", "Limit", "Alert id"]


def _alert_rows(alerts) -> list[list[Any]]:
    return [[a.occurred_at, a.severity, a.status, a.detection.source, a.detection.detection_type, a.title, a.detection.src_ip, a.detection.dst_ip,
             a.detection.dst_port, a.detection.confidence, a.detection.score, a.detection.threshold, a.id] for a in alerts]


def _alert_table(session: Session, stmt, title: str, limit: int = CSV_ROWS) -> Table:
    total = session.scalar(select(func.count()).select_from(stmt.with_only_columns(Alert.id).order_by(None).subquery()))
    order = (alert_service.severity_order(Alert.severity).desc(), Alert.occurred_at, Alert.id)
    return Table(title, ALERT_COLUMNS, _alert_rows(session.scalars(stmt.order_by(*order).limit(limit))), total)


def _explanation_tables(session: Session, detections) -> list[Table]:
    """Stored SHAP explanations of the reported predictions. Reports never compute new ones."""
    ids = [d.prediction_id for d in detections if d.prediction_id]
    stored = session.scalars(select(Explanation).where(Explanation.prediction_id.in_(ids), Explanation.method == "shap").order_by(Explanation.created_at).limit(5)).all()
    tables = []
    for e in stored:
        top = e.result["classes"][0]  # The predicted class comes first.
        rows = [[c["feature"], c["value"], c["contribution"]] for c in top["contributions"][:10]]
        tables.append(Table(f"Explanation of prediction {e.prediction_id}: {top['class']}", ["Feature", "Value", "SHAP contribution"], rows,
                            note=e.result.get("caution")))
    return tables


def _flow_table(session: Session, stmt, title: str, limit: int = CSV_ROWS) -> Table:
    F = NetworkFlow
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = [[f.started_at, f.src_ip, f.src_port, f.dst_ip, f.dst_port, f.protocol, f.duration_us / 1e6, f.fwd_packets, f.bwd_packets, f.fwd_bytes,
             f.bwd_bytes, f.termination, f.not_scored_reason, f.id] for f in session.scalars(stmt.order_by(F.started_at, F.id).limit(limit))]
    return Table(title, ["Start (UTC)", "Source", "Source port", "Destination", "Destination port", "Protocol", "Seconds", "Packets out", "Packets in",
                         "Payload bytes out", "Payload bytes in", "End", "Not scored because", "Flow id"], rows, total)


# ---------------------------------------------------------------- builders

def dataset_profile(session: Session, record_id: uuid.UUID, _: dict) -> Document:
    version = session.get(DatasetVersion, record_id)
    if version is None:
        raise NotFound("Dataset version", record_id)
    stored = datasets.latest_profile(session, version)
    if stored is None:
        raise Conflict("not_profiled", "This dataset version has no profile yet.")
    p = stored.profile
    columns = Table("Columns", ["Column", "Type", "Missing", "Infinite", "Zeros", "Minimum", "Mean", "Maximum", "Deviation"],
                    [[c.get(k) for k in ("name", "type", "missing", "infinite", "zeros", "min", "mean", "max", "std")] for c in p["columns"]])
    tables = [columns]
    for name, values in (p.get("labels") or {}).items():
        counts = values.get("counts", values) if isinstance(values, dict) else values
        if isinstance(counts, dict):
            counts = [{"value": k, "count": v} for k, v in counts.items()]
        if isinstance(counts, list) and counts and isinstance(counts[0], dict):
            keys = list(counts[0])
            tables.insert(0, Table(f"Values of {name}", [k.replace("_", " ").capitalize() for k in keys], [[c.get(k) for k in keys] for c in counts]))
    return Document(
        f"Dataset profile: {version.dataset.name} version {version.version}",
        [("Dataset", version.dataset.name), ("Kind", version.dataset.kind), ("Version", version.version), *_file_facts(version.file), ("Rows", p["row_count"]),
         ("Columns", p["column_count"]), ("Missing values", p["missing_values"]), ("Infinite values", p["infinite_values"]),
         ("Repeated rows", (p.get("duplicates") or {}).get("redundant_rows")), ("Profiled at (UTC)", stored.created_at), ("Profiler version", stored.profiler_version)],
        tables, limitations=[str(w) for w in p.get("warnings", [])], main=columns, references={"dataset_version_id": str(version.id), "sha256": version.file.sha256})


METRICS = ("rows", "accuracy", "macro_precision", "macro_recall", "macro_f1", "weighted_f1", "macro_pr_auc", "benign_false_positive_rate",
           "attack_detection_rate", "attack_precision", "roc_auc", "average_precision")


def model_evaluation(session: Session, record_id: uuid.UUID, _: dict) -> Document:
    model = registry.get_model(session, record_id)
    results = {e.subset: e.metrics for e in model.evaluations if e.subset in ("validation", "test")}
    shown = "test" if "test" in results else "validation"
    metrics = results[shown]
    summary = Table("Results", ["Metric", *results], [[k, *(m.get(k) for m in results.values())] for k in METRICS if any(m.get(k) is not None for m in results.values())])
    tables = [summary]
    main = summary
    if "per_class" in metrics:
        main = Table(f"Per class ({shown} rows)", ["Class", "Support", "Precision", "Recall", "F1", "False positive rate", "Reliable"],
                     [[c["class"], c["support"], c["precision"], c["recall"], c["f1"], c["fpr"], c["reliable"]] for c in metrics["per_class"]],
                     note="A class is marked reliable when at least 30 rows were evaluated.")
        tables.append(main)
        matrix = metrics["confusion_matrix"]
        if len(matrix["classes"]) <= 10:
            tables.append(Table(f"Confusion matrix ({shown} rows)", ["True class", *matrix["classes"]],
                                [[c, *r] for c, r in zip(matrix["classes"], matrix["rows_true_columns_predicted"])]))
    importance = session.scalar(select(Explanation).where(Explanation.model_version_id == model.id, Explanation.method == "shap_global").limit(1))
    if importance:
        tables.append(Table("Most used features", ["Feature", "Mean absolute SHAP"], [[f["feature"], f["mean_abs_shap"]] for f in importance.result["overall"][:15]],
                            note=importance.result.get("caution")))
    run = model.details
    return Document(
        f"Model evaluation: {_model_name(model)}",
        [("Model id", model.id), ("Algorithm", model.algorithm), ("Predicts", model.target), ("Feature set", model.feature_set), ("Status", model.deployment_status),
         ("Training rows", run.get("train_rows")), ("Trained at (UTC)", model.trained_at), ("Training seconds", (run.get("fit") or {}).get("seconds")),
         ("Split id", model.split_id), ("Feature schema id", model.feature_schema_id), ("Artifact SHA-256", model.artifact.sha256),
         ("Hyperparameters", ", ".join(f"{k}={v}" for k, v in model.hyperparameters.items()) or "defaults")],
        tables, main=main, references={"models": [{"id": str(model.id), "name": _model_name(model), "artifact_sha256": model.artifact.sha256}]},
        limitations=["CIC-IDS-Collection was recorded in laboratory networks. Detection quality on other networks is unknown.",
                     "The evaluated rows hold about as many benign as attack rows. Real traffic has far fewer attacks, so precision will be lower there."])


def model_comparison(session: Session, _: Any, parameters: dict) -> Document:
    ids = parameters.get("model_version_ids")
    if not isinstance(ids, list) or not 2 <= len(ids) <= 20:
        raise AppError("models_required", "Choose 2 to 20 models in model_version_ids.", 422)
    try:
        identifiers = [uuid.UUID(str(i)) for i in dict.fromkeys(ids)]
    except ValueError as exc:
        raise AppError("invalid_id", "model_version_ids must contain model ids.", 422) from exc
    models = [registry.get_model(session, i) for i in identifiers]
    rows = []
    for m in models:
        for e in m.evaluations:
            if e.subset in ("validation", "test"):
                latency = e.metrics.get("latency") or {}
                rows.append([_model_name(m), m.target, m.feature_set, e.subset, *(e.metrics.get(k) for k in ("macro_f1", "accuracy", "macro_pr_auc", "roc_auc", "benign_false_positive_rate", "attack_detection_rate")),
                             latency.get("batch_rows_per_second"), m.artifact.size_bytes])
    table = Table("Results", ["Model", "Predicts", "Features", "Rows", "Macro F1", "Accuracy", "PR-AUC", "ROC-AUC", "Benign false positives", "Attacks detected", "Rows per second", "Artifact bytes"], rows)
    groups = {(m.target, m.split_id, tuple(m.classes)) for m in models}
    limits = ["The models predict different targets or use different splits. Their scores cannot be ranked against each other."] if len(groups) > 1 else []
    return Document("Model comparison", [("Models", len(models)), ("Directly comparable", len(groups) == 1)], [table], main=table, limitations=[
        *limits, "Choose a model by its validation results. Test results only describe the final choice."],
        references={"models": [{"id": str(m.id), "name": _model_name(m), "artifact_sha256": m.artifact.sha256} for m in models]})


def _traffic_tables(statistics: dict[str, Any]) -> list[Table]:
    tables = [_pairs("Protocols", statistics.get("transport_protocols") or {}, ("Protocol", "Packets")),
              _pairs("Addresses with the most traffic", statistics.get("top_addresses_by_bytes") or {}, ("Address", "Bytes")),
              _pairs("Flows that no model scored", (statistics.get("flows") or {}).get("not_scored") or {}, ("Reason", "Flows"))]
    if predictions := statistics.get("predictions"):
        tables.append(_pairs("Predicted classes", predictions["predicted_classes"], ("Class", "Flows"), PREDICTION_LIMIT))
    return [t for t in tables if t.rows]


def _context_document(session: Session, title: str, facts: list, statistics: dict, detections, flows, references: dict) -> Document:
    runs = session.scalars(select(DetectionRun).where(DetectionRun.id.in_(select(D.run_id).where(detections)))).all()
    found = _versions_used(session, detections)
    counts = session.execute(select(D.source, D.severity, func.count()).where(detections).group_by(D.source, D.severity).order_by(D.source, D.severity)).all()
    alerts = _alert_table(session, select(Alert).join(D, Alert.detection_id == D.id).where(detections), "Alerts", PDF_ROWS)
    table = _flow_table(session, flows, "Flows")
    tables = [*_traffic_tables(statistics), Table("Detections", ["Source", "Severity", "Detections"], [list(r) for r in counts]), alerts, _versions_table(found), table]
    top = session.scalars(select(D).where(detections, D.prediction_id.is_not(None)).order_by(alert_service.severity_order(D.severity).desc(), D.id).limit(500)).all()
    tables += _explanation_tables(session, top)
    return Document(title, facts, [t for t in tables if t.rows], main=table, limitations=[PREDICTION_LIMIT, *CAPTURE_LIMITATIONS],
                    references={**references, **found, "detection_run_ids": [str(r.id) for r in runs]})


def capture(session: Session, record_id: uuid.UUID, _: dict) -> Document:
    item = session.get(Capture, record_id)
    if item is None:
        raise NotFound("Capture", record_id)
    if item.status != "ready":
        raise Conflict("not_analysed", "The capture has not been analysed.", {"status": item.status})
    facts = [("Capture", item.name), *_file_facts(item.file), ("Packets", item.packet_count), ("Flows", item.flow_count), ("First packet (UTC)", item.first_packet_at),
             ("Last packet (UTC)", item.last_packet_at), ("File truncated", item.details.get("file_truncated")), ("Undecodable packets", item.details.get("undecodable_packets"))]
    flows = select(NetworkFlow).where(NetworkFlow.capture_id == item.id, NetworkFlow.session_id.is_(None))
    return _context_document(session, f"Packet capture analysis: {item.name}", facts, item.details, (D.capture_id == item.id) & D.session_id.is_(None), flows,
                             {"capture_id": str(item.id), "sha256": item.file.sha256})


def session_report(session: Session, record_id: uuid.UUID, _: dict) -> Document:
    item = monitoring.get_session(session, record_id)
    s, flows = item.statistics or {}, (item.statistics or {}).get("flows") or {}
    facts = [("Session", item.id), ("Kind", "offline replay" if item.kind == "replay" else "live monitoring"), ("Status", item.status),
             ("Interface", item.interface), ("Replayed capture", item.settings.get("capture_name")), ("Started (UTC)", item.started_at), ("Ended (UTC)", item.ended_at),
             ("Packets", s.get("packets")), ("Dropped packets", s.get("dropped_packets")), ("Flows", flows.get("stored")), ("Error", item.error_message)]
    facts = [f for f in facts if f[1] is not None]
    document = _context_document(session, f"{'Replay' if item.kind == 'replay' else 'Monitoring'} session", facts, s, D.session_id == item.id,
                                 select(NetworkFlow).where(NetworkFlow.session_id == item.id), {"session_id": str(item.id)})
    if item.kind == "replay":
        document.limitations.insert(0, "A replay repeats stored traffic. It creates no alerts and is not counted as operational traffic.")
    return document


def alerts(session: Session, _: Any, parameters: dict) -> Document:
    allowed = {"status", "severity", "source", "detection_type", "address", "capture_id", "session_id", "group_id", "time_from", "time_to"}
    filters = {k: v for k, v in parameters.items() if v is not None}
    if unknown := set(filters) - allowed:
        raise AppError("unknown_filters", f"Unknown filters: {sorted(unknown)}.", 422, {"allowed": sorted(allowed)})
    values: dict[str, Any] = {}
    try:
        for key, value in filters.items():
            values[key] = uuid.UUID(str(value)) if key.endswith("_id") else datetime.fromisoformat(str(value)) if key.startswith("time_") else str(value)
    except ValueError as exc:
        raise AppError("invalid_filter", "A filter value is not valid.", 422) from exc
    if any(isinstance(v, datetime) and v.tzinfo is None for v in values.values()):
        raise AppError("invalid_filter", "Times need an offset, for example 2026-01-31T10:00:00Z.", 422)
    if "address" in values:
        import ipaddress

        try:
            ipaddress.ip_address(values["address"])
        except ValueError as exc:
            raise AppError("invalid_address", "The address is not a valid IPv4 or IPv6 address.", 422) from exc
    stmt = alert_service.filtered(**values)
    table = _alert_table(session, stmt, "Alerts")
    chosen = select(D.id).where(D.id.in_(stmt.with_only_columns(Alert.detection_id).order_by(None)))
    references = _versions_used(session, D.id.in_(chosen))
    summary = session.execute(stmt.with_only_columns(Alert.severity, Alert.status, func.count()).order_by(None).group_by(Alert.severity, Alert.status)).all()
    facts = [("Alerts", table.total), *((k.replace("_", " ").capitalize(), v) for k, v in filters.items())]
    return Document("Alerts", facts, [Table("Summary", ["Severity", "Status", "Alerts"], [list(r) for r in summary]), _versions_table(references), table],
                    main=table, limitations=[PREDICTION_LIMIT], references=references)


def _case(kind: str) -> Callable[[Session, uuid.UUID, dict], Document]:
    def build(session: Session, record_id: uuid.UUID, _: dict) -> Document:
        item = cases.get_case(session, kind, record_id)
        links = session.scalars(select(CaseLink).where(CaseLink.case_id == item.id).order_by(CaseLink.id)).all()
        evidence = session.scalars(select(CaseEvidence).where(CaseEvidence.case_id == item.id).order_by(CaseEvidence.created_at)).all()
        findings = session.scalars(select(CaseFinding).where(CaseFinding.case_id == item.id).order_by(CaseFinding.id)).all()
        notes = session.scalars(select(CaseNote).where(CaseNote.case_id == item.id).order_by(CaseNote.id)).all()
        history = session.scalars(select(ActivityEvent).where(ActivityEvent.case_id == item.id).order_by(ActivityEvent.created_at, ActivityEvent.id)).all()
        linked = session.scalars(select(Alert).where(Alert.id.in_([x.alert_id for x in links if x.alert_id])).order_by(Alert.occurred_at)).all()
        related = Table("Related records", ["Kind", "Record", "Details", "Still stored"], [
            [x.kind, x.snapshot.get("title") or x.snapshot.get("ip") or x.snapshot["id"],
             ", ".join(f"{k}: {v}" for k, v in x.snapshot.items() if k not in ("id", "title") and v is not None), getattr(x, f"{x.kind}_id") is not None] for x in links],
            note="Details are kept as they were when the record was linked.")
        tables = [
            Table("Findings of the analyst", ["Title", "Verdict", "Severity", "Description", "Added (UTC)"], [[f.title, f.verdict, f.severity, f.description, f.created_at] for f in findings]),
            related, Table("Alerts", ALERT_COLUMNS, _alert_rows(linked)),
            Table("Evidence", ["Title", "Kind", "SHA-256", "Description", "Added (UTC)"], [[e.title, e.kind, e.sha256, e.description, e.created_at] for e in evidence]),
            Table("Notes", ["Added (UTC)", "Note"], [[n.created_at, n.text] for n in notes]),
            *_explanation_tables(session, [a.detection for a in linked]),
        ]
        timeline = Table("Timeline", ["Time (UTC)", "Action", "Event"], [[e.created_at, e.action, e.title] for e in history])
        # The CSV file lists every part of the case in one table.
        main = Table("Case records", ["Section", "Time (UTC)", "Title", "Severity", "Details", "Reference"], [
            *(["finding", f.created_at, f.title, f.severity, f"{f.verdict}: {f.description}", f.id] for f in findings),
            *(["alert", a.occurred_at, a.title, a.severity, a.status, a.id] for a in linked),
            *([f"related {x.kind}", x.created_at, x.snapshot.get("title") or x.snapshot.get("ip") or x.snapshot["id"], x.snapshot.get("severity"), "", x.snapshot["id"]] for x in links if x.kind != "alert"),
            *(["evidence", e.created_at, e.title, None, e.description, e.sha256] for e in evidence),
            *(["note", n.created_at, n.text, None, "", n.id] for n in notes),
            *(["timeline", e.created_at, e.title, e.severity, e.action, e.id] for e in history)])
        references = _versions_used(session, D.id.in_([a.detection_id for a in linked]))
        facts = [("Reference", item.reference), ("Title", item.title), ("Severity", item.severity), ("Status", item.status), ("Owner", item.owner),
                 ("Created (UTC)", item.created_at), ("Resolved (UTC)", item.resolved_at), ("Resolution", item.resolution)]
        return Document(f"{kind.capitalize()} {item.reference}: {item.title}", [f for f in facts if f[1] is not None], [t for t in (*tables, _versions_table(references), timeline) if t.rows],
                        [("Description", item.description)] if item.description else [], [PREDICTION_LIMIT], main, references)
    return build


def validation_run(session: Session, record_id: uuid.UUID, _: dict) -> Document:
    from app.models import ValidationResult

    run = validation.get_run(session, record_id)
    if run.status != "completed":
        raise Conflict("not_finished", "The validation run has no results.", {"status": run.status, "error": run.error_message})
    r = run.results
    keys = ("records", "true_positives", "false_positives", "true_negatives", "false_negatives", "precision", "recall", "f1", "false_positive_rate")
    tables = [Table("Attack detection", ["Candidate", *(k.replace("_", " ").capitalize() for k in keys)],
                    [[c["candidate"], *((c["attack_detection"] or {}).get(k) for k in keys)] for c in r["candidates"]],
                    note=None if any(c["attack_detection"] for c in r["candidates"]) else "No ground truth was available, so no quality can be stated.")]
    for c in r["candidates"]:
        if c["per_label"]:
            tables.append(Table(f"Per label: {c['candidate']}", ["Label", "Records", "Flagged", "Share flagged", "Reliable"], [[p[k] for k in ("label", "records", "flagged", "flagged_rate", "reliable")] for p in c["per_label"]]))
        if matrix := (c.get("classes") or {}).get("confusion_matrix"):
            if len(matrix["classes"]) <= 10:
                tables.append(Table(f"Confusion matrix: {c['candidate']}", ["True class", *matrix["classes"]], [[n, *v] for n, v in zip(matrix["classes"], matrix["rows_true_columns_predicted"])]))
    if events := r.get("detection_events"):
        tables.append(Table("Detections", ["Time (UTC)", "Source", "Severity", "Title"], [[e["occurred_at"], e["source"], e["severity"], e["title"]] for e in events]))
    stored = session.scalars(select(ValidationResult).where(ValidationResult.run_id == run.id).order_by(ValidationResult.id)).all()
    main = Table("Checked records", ["Candidate", "Outcome", "Truth", "Predicted", "Confidence", "Correct class", "Source row", "Flow id"],
                 [[v.candidate, v.outcome, v.truth, v.predicted, v.confidence, v.correct_class, v.source_row, v.flow_id] for v in stored],
                 note="Mistakes are kept first, up to a limit per outcome. The totals above count every record.")
    model = session.get(ModelVersion, run.model_version_id) if run.model_version_id else None
    latency = {k: v for k, v in (r.get("latency") or {}).items() if not isinstance(v, dict) and k != "note"}
    facts = [("Test id", run.id), ("Test", run.name), ("Type", r["evaluation_type"].replace("_", " ")), ("Model", _model_name(model)), ("Split id", run.split_id), ("Capture id", run.capture_id),
             ("Started (UTC)", run.started_at), ("Completed (UTC)", run.completed_at), *((k.replace("_", " ").capitalize(), v) for k, v in latency.items())]
    rule_ids = [c["rule_version_id"] for c in r["candidates"] if c.get("rule_version_id")]
    return Document(f"Validation: {run.name}", [f for f in facts if f[1] is not None], [*tables, main], main=main, limitations=run.limitations,
                    references={"models": [{"id": str(model.id), "name": _model_name(model), "artifact_sha256": model.artifact.sha256}] if model else [], "rules": rule_ids,
                                "configuration": run.configuration})


def reanalysis_report(session: Session, record_id: uuid.UUID, _: dict) -> Document:
    item = reanalysis.get(session, record_id)
    changes = reanalysis.changes_table(session, item)
    c = item.comparison
    main = Table("Changed records", [n.replace("_", " ").capitalize() for n in changes.column_names],
                 [list(r.values()) for r in changes.slice(0, CSV_ROWS).to_pylist()], changes.num_rows)
    facts = [("Analysis", item.name), ("Source SHA-256", item.source_sha256), ("Earlier model", f"{c['baseline']['name']} v{c['baseline']['version']}"),
             ("New model", f"{c['candidate']['name']} v{c['candidate']['version']}"), ("Compared records", c["compared_records"]), ("Changed", c["changed"]), ("Agreement", c["agreement"]),
             ("Compared as", c["level"].replace("_", " ")), ("Completed (UTC)", item.completed_at)]
    transitions = Table("Class changes", ["Earlier", "New", "Records"], [[t["from"], t["to"], t["records"]] for t in c["transitions"]])
    return Document(f"Historical re-analysis: {item.name}", facts, [transitions, main], main=main, limitations=c["notes"],
                    references={"models": [c["baseline"], c["candidate"]], "feature_schema_id": str(item.feature_schema_id), "sha256": item.source_sha256})


BUILDERS: dict[str, tuple[str, bool, Callable[[Session, Any, dict], Document]]] = {
    "dataset_profile": ("Profile of a dataset version (record_id: dataset version)", True, dataset_profile),
    "model_evaluation": ("Results of one model (record_id: model version)", True, model_evaluation),
    "model_comparison": ("Models side by side (parameters: model_version_ids)", False, model_comparison),
    "capture": ("Packet capture analysis (record_id: capture)", True, capture),
    "session": ("Live session or replay (record_id: session)", True, session_report),
    "alerts": ("Alerts (parameters: the filters of the alert list)", False, alerts),
    "investigation": ("One investigation (record_id: investigation)", True, _case("investigation")),
    "incident": ("One incident (record_id: incident)", True, _case("incident")),
    "validation": ("One validation run (record_id: validation run)", True, validation_run),
    "reanalysis": ("One historical re-analysis (record_id: analysis)", True, reanalysis_report),
}


# ---------------------------------------------------------------- rendering

def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".") if abs(value) < 1e6 else f"{value:,.0f}"
    return str(value)


def safe_cell(value: Any) -> Any:
    """Keep numbers as numbers. Text that a spreadsheet could run as a formula gets a leading apostrophe."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = value.isoformat() if isinstance(value, datetime) else str(value)
    return f"'{text}" if text.lstrip()[:1] in ("=", "+", "-", "@") or text[:1] in ("\t", "\r", "\n") else text


def csv_bytes(columns: list[str], rows: list[list[Any]], header: bool = True) -> bytes:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    if header:
        writer.writerow([safe_cell(c) for c in columns])
    writer.writerows([safe_cell(v) for v in row] for row in rows)
    return buffer.getvalue().encode("utf-8-sig" if header else "utf-8")  # The mark makes Excel read UTF-8.


def pdf_bytes(document: Document, created: datetime) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import CondPageBreak, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

    styles = getSampleStyleSheet()
    accent = colors.HexColor("#0b5c66")
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=7, leading=9)
    head = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9, leading=12)
    title = ParagraphStyle("title", parent=styles["Title"], alignment=0, fontSize=17, leading=21, textColor=accent)
    section = ParagraphStyle("section", parent=styles["Heading2"], fontSize=12, spaceBefore=10, textColor=accent)
    page = landscape(A4)
    width = page[0] - 30 * mm
    # The built-in fonts cover Latin-1 only; other characters are shown as "?" instead of a black box.
    plain = lambda v: escape(_text(v).encode("latin-1", "replace").decode("latin-1"))  # noqa: E731

    def grid(columns: list[str], rows: list[list[Any]], widths=None):
        data = [[Paragraph(plain(c), head) for c in columns], *([Paragraph(plain(v), cell) for v in row] for row in rows)]
        table = LongTable(data, colWidths=widths or _widths(columns, rows, width), repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), accent), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d3d6")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7f8")]), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return table

    story: list[Any] = [Paragraph(plain(document.title), title), Paragraph(f"ThreatPlatform report, created {_text(created)} UTC from stored records", body), Spacer(1, 6)]
    story.append(grid(["Item", "Value"], [list(f) for f in document.facts], [55 * mm, width - 55 * mm]))
    for heading, text in document.texts:
        story += [Paragraph(plain(heading), section), *(Paragraph(plain(line) or "&nbsp;", body) for line in text.splitlines())]
    for table in document.tables:
        story += [CondPageBreak(35 * mm), Paragraph(plain(table.title), section)]  # no heading alone at the end of a page
        if table.note:
            story.append(Paragraph(plain(table.note), body))
        shown, total = table.rows[:PDF_ROWS], table.total if table.total is not None else len(table.rows)
        if total > len(shown):
            story.append(Paragraph(f"The first {len(shown):,} of {total:,} records. The CSV report contains up to {CSV_ROWS:,} records of the main table.", body))
        story += [grid(table.columns, shown)] if shown else [Paragraph("No records.", body)]
    if document.limitations:
        story += [CondPageBreak(25 * mm), Paragraph("Limitations", section), *(Paragraph("- " + plain(text), body) for text in document.limitations)]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.drawString(15 * mm, 8 * mm, document.title.encode("latin-1", "replace").decode("latin-1")[:120])
        canvas.drawRightString(page[0] - 15 * mm, 8 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=page, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=15 * mm, title=document.title, author="ThreatPlatform").build(
        story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _widths(columns: list[str], rows: list[list[Any]], width: float) -> list[float]:
    """Give every column room for its longest word where possible, and share the rest by typical text length."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    padding, longest, typical = 8, [], []
    for i, column in enumerate(columns):
        texts = [_text(r[i]) for r in rows[:PDF_ROWS]]
        words = [stringWidth(w, "Helvetica-Bold", 7) for w in column.split()] + [stringWidth(w, "Helvetica", 7) for t in texts for w in t.split()]
        longest.append(min(max(words, default=10), 150) + padding)
        typical.append(min(sum(map(len, texts)) / max(1, len(texts)), 60) + 1)
    needed = sum(longest)
    if needed >= width:
        return [width * w / needed for w in longest]
    return [w + (width - needed) * t / sum(typical) for w, t in zip(longest, typical)]


# ---------------------------------------------------------------- service

def get(session: Session, report_id: uuid.UUID) -> Report:
    report = session.get(Report, report_id)
    if report is None:
        raise NotFound("Report", report_id)
    return report


def create(session: Session, kind: str, format: str, record_id: uuid.UUID | None, parameters: dict[str, Any]) -> Report:
    if kind not in BUILDERS:
        raise AppError("unknown_report", f"Choose one of {sorted(BUILDERS)}.", 422)
    _, needs_record, build = BUILDERS[kind]
    if needs_record != (record_id is not None):
        raise AppError("record_id", f"A {kind} report {'needs' if needs_record else 'does not take'} a record_id.", 422)
    document, created, report_id = build(session, record_id, parameters), utcnow(), uuid.uuid4()
    content = pdf_bytes(document, created) if format == "pdf" else csv_bytes(document.main.columns, document.main.rows)
    name = storage.sanitise_filename(f"{kind}-{created:%Y%m%d-%H%M%S}-{report_id.hex[:8]}.{format}")
    path = storage.resolve("reports", name)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(content)
        os.chmod(path, stat.S_IREAD)
        file = StoredFile(area="reports", relative_path=name, original_filename=name, format=format, size_bytes=len(content), sha256=storage.sha256_file(path))
        report = Report(id=report_id, kind=kind, format=format, title=document.title[:300], created_at=created, file=file,
                        parameters={"record_id": str(record_id) if record_id else None, **{k: _plain(v) for k, v in parameters.items()}},
                        details={"references": document.references, "main_table_rows": len(document.main.rows), "main_table_total": document.main.total or len(document.main.rows),
                                 "limitations": document.limitations})
        session.add(report)
        session.commit()
    except BaseException:
        session.rollback()
        if path.exists():
            os.chmod(path, stat.S_IWRITE)
            path.unlink()
        raise
    return report


def _plain(value: Any) -> Any:
    return [str(v) for v in value] if isinstance(value, list) else value if value is None or isinstance(value, (bool, int, float)) else str(value)


def host_rows(hosts: list[Host]) -> list[list[Any]]:
    """Rows for a host export, with the observed identities."""
    values = lambda h, kind: "; ".join(o.value for o in h.observations if o.kind == kind)  # noqa: E731
    return [[h.ip, values(h, "hostname"), values(h, "mac"), h.first_seen, h.last_seen, h.flows_as_source, h.flows_as_destination, h.wire_bytes, h.capture_id, h.session_id, h.id] for h in hosts]
