"""Aggregates for the command centre and historical analytics, always from database queries.

Counting rules
  - Operational traffic is the original analysis of each capture plus live sessions. Replays, re-analyses,
    rule tests and validation runs repeat traffic, so they are reported separately and never added.
  - A flow counts once, however many detectors reported it.
  - Dataset rows are shown on their own. They have no addresses and often are labelled laboratory data.
"""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, func, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.database.base import utcnow
from app.models import (
    Alert,
    AlertGroup,
    AnomalyResult,
    Capture,
    Case,
    DetectionEvent,
    DetectionFlow,
    InferenceRun,
    ModelDeployment,
    ModelVersion,
    MonitoringSession,
    NetworkFlow,
    Prediction,
    PredictionFeedback,
    ValidationRun,
)
from app.services.alerts import operational
from app.services.cases import OPEN

F, D, A, R, P, N = NetworkFlow, DetectionEvent, Alert, InferenceRun, Prediction, AnomalyResult
INTERVALS = {"minute": timedelta(minutes=1), "hour": timedelta(hours=1), "day": timedelta(days=1), "week": timedelta(weeks=1)}
MAX_POINTS = 1500
READABLE_POINTS = 200
BENIGN = "Benign"
COUNTING = (
    "Operational numbers cover the original analysis of each capture and live sessions. Replays, re-analyses, rule tests and "
    "validation runs are not added to them, and a flow counts once however many detectors reported it."
)
ORIGINAL = R.source.in_(("capture", "live"))


class Window:
    """Optional limits on traffic time and source, applied in the same way everywhere.

    `source`, `severity` and `detection_type` describe detections, so they limit detections and alerts but never traffic or predictions.
    """

    def __init__(self, time_from: datetime | None = None, time_to: datetime | None = None, origin: str | None = None,
                 capture_id=None, session_id=None, source: str | None = None, severity: str | None = None, detection_type: str | None = None):
        if time_from and time_to and time_from >= time_to:
            raise AppError("invalid_range", "time_from must be before time_to.", 422)
        self.time_from, self.time_to, self.origin = time_from, time_to, origin
        self.capture_id, self.session_id = capture_id, session_id
        self.source, self.severity, self.detection_type = source, severity, detection_type

    def _time(self, stmt, column):
        stmt = stmt.where(column >= self.time_from) if self.time_from else stmt
        return stmt.where(column < self.time_to) if self.time_to else stmt

    def flows(self, stmt):
        stmt = stmt.where(operational())
        if self.origin:
            stmt = stmt.where(F.session_id.is_(None) if self.origin == "capture" else F.session_id.is_not(None))
        if self.capture_id:
            stmt = stmt.where(F.capture_id == self.capture_id)
        if self.session_id:
            stmt = stmt.where(F.session_id == self.session_id)
        return self._time(stmt, F.started_at)

    def detections(self, stmt):
        stmt = stmt.where(D.origin == self.origin if self.origin else D.origin != "replay")
        if self.capture_id:
            stmt = stmt.where(D.capture_id == self.capture_id)
        if self.session_id:
            stmt = stmt.where(D.session_id == self.session_id)
        for column, value in ((D.source, self.source), (D.severity, self.severity), (D.detection_type, self.detection_type)):
            stmt = stmt.where(column == value) if value else stmt
        return self._time(stmt, D.occurred_at)

    def alerts(self, *columns):
        """Alerts of the selected traffic. An alert has the time and the source of its detection."""
        return self.detections(select(*columns).select_from(A).join(D, A.detection_id == D.id))

    def describe(self) -> dict[str, Any]:
        return {"time_from": self.time_from, "time_to": self.time_to, "origin": self.origin,
                "capture_id": self.capture_id, "session_id": self.session_id,
                "source": self.source, "severity": self.severity, "detection_type": self.detection_type}


def _counts(session: Session, stmt) -> dict[str, int]:
    return {str(k): int(n) for k, n in session.execute(stmt)}


def flow_totals(session: Session, window: Window) -> dict[str, Any]:
    origin = case((F.session_id.is_(None), "capture"), else_="live").label("origin")
    stmt = select(origin, func.count(), func.sum(F.wire_bytes), func.sum(F.fwd_packets + F.bwd_packets), func.count(F.not_scored_reason))
    by_origin = {
        o: {"flows": int(n), "wire_bytes": int(b), "packets": int(p), "not_scored": int(u)}
        for o, n, b, p, u in session.execute(window.flows(stmt).group_by(text("origin")))
    }
    total = {k: sum(v[k] for v in by_origin.values()) for k in ("flows", "wire_bytes", "packets", "not_scored")}
    return {**total, "by_origin": by_origin}


def prediction_classes(session: Session, window: Window) -> dict[str, int]:
    """Class of each operational flow in its original analysis."""
    stmt = select(P.predicted, func.count()).join(R, P.run_id == R.id).join(F, P.flow_id == F.id).where(ORIGINAL)
    return _counts(session, window.flows(stmt).group_by(P.predicted).order_by(func.count().desc()))


def anomaly_totals(session: Session, window: Window) -> dict[str, int]:
    stmt = select(func.count(), func.count().filter(N.is_anomaly)).select_from(N)
    stmt = stmt.join(R, N.run_id == R.id).join(F, N.flow_id == F.id).where(ORIGINAL)
    scored, flagged = session.execute(window.flows(stmt)).one()
    return {"scored": scored, "flagged": flagged}


def suspicious_flows(session: Session, window: Window) -> int:
    """Different flows with at least one detection above info."""
    direct = window.detections(select(D.flow_id).where(D.flow_id.is_not(None), D.severity != "info"))
    linked = select(DetectionFlow.flow_id).join(D, DetectionFlow.detection_id == D.id).where(D.severity != "info")
    return session.scalar(select(func.count()).select_from(direct.union(window.detections(linked)).subquery()))


def dataset_totals(session: Session, window: Window) -> dict[str, Any]:
    """Scored rows of uploaded or registered files, by processing time."""
    stmt = select(R).where(R.source == "dataset", R.status == "completed")
    if window.time_from:
        stmt = stmt.where(R.created_at >= window.time_from)
    if window.time_to:
        stmt = stmt.where(R.created_at < window.time_to)
    latest = {run.dataset_version_id: run for run in session.scalars(stmt.order_by(R.created_at))}
    classes: dict[str, int] = {}
    for run in latest.values():
        for name, count in (run.summary.get("predicted_classes") or {}).items():
            classes[name] = classes.get(name, 0) + count
    return {"files": len(latest), "rows": sum(r.row_count for r in latest.values()), "predicted_classes": classes,
            "source": "uploaded or registered datasets",
            "note": "By processing time. Only the latest completed run of each file counts. Dataset rows have no addresses."}


def _key_metrics(model: ModelVersion) -> dict[str, dict]:
    keys = ("accuracy", "macro_f1", "benign_false_positive_rate", "attack_detection_rate", "roc_auc")
    return {e.subset: {k: e.metrics[k] for k in keys if e.metrics.get(k) is not None}
            for e in model.evaluations if e.subset in ("validation", "test")}


def _validation_summary(run: ValidationRun) -> dict[str, Any]:
    return {"id": run.id, "name": run.name, "kind": run.kind, "evaluation_type": run.results["evaluation_type"], "completed_at": run.completed_at,
            "candidates": [{"candidate": c["candidate"], "attack_detection": c["attack_detection"]} for c in run.results["candidates"]]}


def overview(session: Session, window: Window) -> dict[str, Any]:
    classes = prediction_classes(session, window)
    scored, normal = sum(classes.values()), classes.get(BENIGN, 0)
    by_status = _counts(session, window.alerts(A.status, func.count()).group_by(A.status))
    by_severity = _counts(session, window.alerts(A.severity, func.count()).group_by(A.severity))
    recent = session.scalars(window.alerts(A).order_by(A.occurred_at.desc(), A.id).limit(10)).all()
    live = session.scalar(select(MonitoringSession).where(MonitoringSession.kind == "live", MonitoringSession.status == "running").limit(1))
    last_live = session.scalar(select(func.max(MonitoringSession.created_at)).where(MonitoringSession.kind == "live"))
    cases = {(k, s): n for k, s, n in session.execute(select(Case.kind, Case.status, func.count()).group_by(Case.kind, Case.status))}
    deployments = session.scalars(select(ModelDeployment).where(ModelDeployment.deactivated_at.is_(None)).order_by(ModelDeployment.slot)).all()
    validations = session.scalars(
        select(ValidationRun).where(ValidationRun.status == "completed").order_by(ValidationRun.created_at.desc()).limit(5)).all()

    def summarise(kind: str) -> dict[str, Any]:
        statuses = {s: n for (k, s), n in cases.items() if k == kind}
        return {"open": sum(n for s, n in statuses.items() if s in OPEN), "by_status": statuses}

    return {
        "generated_at": utcnow(), "window": window.describe(), "counting_rules": COUNTING,
        "traffic": {**flow_totals(session, window), "source": "packet captures and live monitoring",
                    "stored_captures": session.scalar(select(func.count()).select_from(Capture))},
        "predictions": {"scored_flows": scored, "predicted_normal": normal, "predicted_malicious": scored - normal, "classes": classes,
                        "note": "Model predictions, not confirmed attacks."},
        "anomalies": anomaly_totals(session, window),
        "suspicious_flows": suspicious_flows(session, window),
        "detections_by_source": _counts(session, window.detections(select(D.source, func.count())).group_by(D.source)),
        "alerts": {"total": sum(by_status.values()), "by_status": by_status, "by_severity": by_severity,
                   "groups": session.scalar(window.alerts(func.count(A.group_id.distinct()))), "recent": recent},
        "investigations": summarise("investigation"),
        "incidents": summarise("incident"),
        "monitoring": {"live": live is not None, "session_id": live.id if live else None, "interface": live.interface if live else None,
                       "last_live_session_at": last_live},
        "datasets": dataset_totals(session, window),
        "models": [{"slot": d.slot, "model_version_id": d.model_version_id, "name": d.model.name, "version": d.model.version,
                    "evaluations": _key_metrics(d.model)} for d in deployments],
        "validations": [_validation_summary(v) for v in validations],
    }


def _suitable_interval(session: Session, window: Window) -> str:
    """The shortest interval that still gives a readable chart for the selected records."""
    limits = [session.execute(window.flows(select(func.min(F.started_at), func.max(F.started_at)))).one(),
              session.execute(window.detections(select(func.min(D.occurred_at), func.max(D.occurred_at)))).one()]
    known = [(first, last) for first, last in limits if first]
    if not known:
        return "hour"
    length = max(last for _, last in known) - min(first for first, _ in known)
    return next((name for name, size in sorted(INTERVALS.items(), key=lambda i: i[1]) if length / size <= READABLE_POINTS), "week")


def _check_interval(session: Session, interval: str, limits) -> None:
    """Refuse requests that would return more points than a chart can use."""
    if interval not in INTERVALS:
        raise AppError("invalid_interval", f"Choose one of {sorted(INTERVALS)}.", 422)
    first, last = session.execute(limits).one()
    if first and (last - first) / INTERVALS[interval] > MAX_POINTS:
        raise AppError("interval_too_small", f"This interval gives more than {MAX_POINTS} points. Choose a longer interval or a shorter time range.",
                       422, {"first": first, "last": last})


def trends(session: Session, window: Window, interval: str) -> dict[str, Any]:
    """Series by traffic time. Intervals without any record are left out."""
    if interval == "auto":
        interval = _suitable_interval(session, window)
    _check_interval(session, interval, window.flows(select(func.min(F.started_at), func.max(F.started_at))))
    _check_interval(session, interval, window.detections(select(func.min(D.occurred_at), func.max(D.occurred_at))))
    at = text("at")
    flow_time = func.date_trunc(interval, F.started_at, "UTC").label("at")
    event_time = func.date_trunc(interval, D.occurred_at, "UTC").label("at")
    traffic = window.flows(select(flow_time, func.count(), func.sum(F.wire_bytes), func.sum(F.fwd_packets + F.bwd_packets)))
    predicted = select(flow_time, P.predicted, func.count()).select_from(P).join(R, P.run_id == R.id).join(F, P.flow_id == F.id).where(ORIGINAL)
    anomalies = select(flow_time, func.count(), func.count().filter(N.is_anomaly)).select_from(N)
    anomalies = anomalies.join(R, N.run_id == R.id).join(F, N.flow_id == F.id).where(ORIGINAL)
    detections = window.detections(select(event_time, D.source, D.severity, func.count())).group_by(at, D.source, D.severity)
    alerts = window.alerts(event_time, A.severity, func.count()).group_by(at, A.severity)
    run = session.execute
    return {
        "interval": interval, "window": window.describe(), "counting_rules": COUNTING,
        "traffic": [{"at": t, "flows": n, "wire_bytes": int(b), "packets": int(p)} for t, n, b, p in run(traffic.group_by(at).order_by(at))],
        "predictions": [{"at": t, "class": c, "flows": n} for t, c, n in run(window.flows(predicted).group_by(at, P.predicted).order_by(at, P.predicted))],
        "anomalies": [{"at": t, "scored": n, "flagged": k} for t, n, k in run(window.flows(anomalies).group_by(at).order_by(at))],
        "detections": [{"at": t, "source": s, "severity": v, "count": n} for t, s, v, n in run(detections.order_by(at, D.source, D.severity))],
        "alerts": [{"at": t, "severity": s, "count": n} for t, s, n in run(alerts.order_by(at, A.severity))],
    }


def detection_statistics(session: Session, window: Window) -> dict[str, Any]:
    columns = (D.source, D.detection_type, D.severity)
    frequency = window.detections(select(*columns, func.count(), func.min(D.occurred_at), func.max(D.occurred_at)))
    frequency = frequency.group_by(*columns).order_by(func.count().desc()).limit(100)
    decided: dict[str, dict[str, int]] = {}
    for source, status, count in session.execute(window.alerts(D.source, A.status, func.count()).group_by(D.source, A.status)):
        decided.setdefault(source, {})[status] = count

    def top(column) -> list[dict[str, Any]]:
        stmt = window.alerts(column, func.count()).where(column.is_not(None)).group_by(column).order_by(func.count().desc(), column).limit(10)
        return [{"address": str(ip), "alerts": n} for ip, n in session.execute(stmt)]

    groups = select(AlertGroup).where(AlertGroup.id.in_(window.alerts(A.group_id))).order_by(AlertGroup.alert_count.desc(), AlertGroup.id).limit(10)
    return {
        "window": window.describe(), "counting_rules": COUNTING,
        "frequency": [{"source": s, "detection_type": t, "severity": v, "count": n, "first": a, "last": b}
                      for s, t, v, n, a, b in session.execute(frequency)],
        "alert_status_by_source": decided, "top_sources": top(D.src_ip), "top_destinations": top(D.dst_ip),
        "largest_groups": [{"id": g.id, "title": g.title, "severity": g.severity, "alerts": g.alert_count,
                            "first_occurrence": g.first_occurrence, "last_occurrence": g.last_occurrence} for g in session.scalars(groups)],
    }


def case_statistics(session: Session) -> dict[str, Any]:
    result = {}
    for kind in ("investigation", "incident"):
        rows = session.execute(select(Case.status, Case.severity, func.count()).where(Case.kind == kind).group_by(Case.status, Case.severity)).all()
        seconds = session.scalar(select(func.avg(func.extract("epoch", Case.resolved_at - Case.created_at))).where(
            Case.kind == kind, Case.resolved_at.is_not(None)))
        by_status: dict[str, int] = {}
        by_severity: dict[str, int] = {}
        for status, severity, n in rows:
            by_status[status] = by_status.get(status, 0) + n
            by_severity[severity] = by_severity.get(severity, 0) + n
        result[f"{kind}s"] = {"total": sum(by_status.values()), "by_status": by_status, "by_severity": by_severity,
                              "mean_hours_to_resolve": round(float(seconds) / 3600, 3) if seconds is not None else None}
    return result


def model_observations(session: Session, window: Window) -> dict[str, Any]:
    """How models behaved on operational traffic. Without labels this is not accuracy."""
    stmt = select(P.model_version_id, func.count(), func.avg(P.confidence), func.count().filter(P.predicted != BENIGN),
                  func.count().filter(P.confidence < 0.7))
    stmt = stmt.select_from(P).join(R, P.run_id == R.id).join(F, P.flow_id == F.id).where(ORIGINAL)
    rows = session.execute(window.flows(stmt).group_by(P.model_version_id)).all()
    verdicts: dict[Any, dict[str, int]] = {}
    stmt = select(P.model_version_id, PredictionFeedback.verdict, func.count()).join(P, PredictionFeedback.prediction_id == P.id)
    for model_id, verdict, n in session.execute(stmt.group_by(P.model_version_id, PredictionFeedback.verdict)):
        verdicts.setdefault(model_id, {})[verdict] = n
    models = {m.id: m for m in session.scalars(select(ModelVersion).where(ModelVersion.id.in_([r[0] for r in rows])))}
    return {
        "window": window.describe(),
        "operational": [
            {"model_version_id": i, "name": models[i].name, "version": models[i].version, "flows": n, "mean_confidence": round(float(c), 6),
             "predicted_malicious": m, "low_confidence": low, "analyst_verdicts": verdicts.get(i, {})} for i, n, c, m, low in rows],
        "note": "Operational traffic has no ground truth, so these numbers are not accuracy. Labelled results are in the validation "
                "statistics and in the model registry.",
    }


def validation_statistics(session: Session, limit: int = 50) -> dict[str, Any]:
    rows = session.scalars(select(ValidationRun).where(ValidationRun.status == "completed").order_by(ValidationRun.created_at.desc()).limit(limit))
    return {"note": "Offline evaluations. They are separate from operational traffic.", "runs": [_validation_summary(v) for v in rows]}
