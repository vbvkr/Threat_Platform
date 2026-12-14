"""Alert states, their history and alert groups."""

import uuid
from typing import Any

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.detection import policy
from app.models import Alert, AlertGroup, DetectionEvent, MonitoringSession, NetworkFlow, Prediction, PredictionFeedback
from app.services.activity import record

TRANSITIONS = {
    "new": {"acknowledged", "investigating", "resolved", "false_positive"},
    "acknowledged": {"investigating", "resolved", "false_positive"},
    "investigating": {"acknowledged", "resolved", "false_positive"},
    "resolved": {"investigating"},
    "false_positive": {"investigating"},
}
FINAL = ("resolved", "false_positive")
MAX_BULK = 1000


def severity_order(column):
    """Severity names in their order of urgency, for sorting."""
    return case({name: i for i, name in enumerate(policy.ORDER)}, value=column)


def operational():
    """Original capture analyses and live sessions. Replays repeat traffic and would count it twice."""
    return or_(NetworkFlow.session_id.is_(None), NetworkFlow.session_id.in_(
        select(MonitoringSession.id).where(MonitoringSession.kind == "live")))


def get_alert(session: Session, alert_id: uuid.UUID, lock: bool = False) -> Alert:
    stmt = select(Alert).where(Alert.id == alert_id)
    alert = session.scalar(stmt.with_for_update(of=Alert).execution_options(populate_existing=True) if lock else stmt)
    if alert is None:
        raise NotFound("Alert", alert_id)
    return alert


def get_group(session: Session, group_id: uuid.UUID) -> AlertGroup:
    group = session.get(AlertGroup, group_id)
    if group is None:
        raise NotFound("Alert group", group_id)
    return group


def _change(session: Session, alert: Alert, status: str, note: str | None, case_id=None) -> None:
    if status not in TRANSITIONS[alert.status]:
        raise Conflict("invalid_transition", f"An alert that is {alert.status} cannot become {status}.",
                       {"alert_id": alert.id, "allowed": sorted(TRANSITIONS[alert.status])})
    if status in FINAL and not (note and note.strip()):
        raise AppError("note_required", "Say why the alert is resolved or a false positive.", 422)
    record(session, "alert", status, f"Alert {status.replace('_', ' ')}: {alert.title}", severity=alert.severity, alert_id=alert.id, case_id=case_id,
           details={"from": alert.status, "to": status, "note": note})
    alert.status = status
    alert.resolution_note = note if status in FINAL else None
    detection = alert.detection
    if status == "false_positive" and detection.prediction_id and session.get(Prediction, detection.prediction_id):
        # The analyst's verdict also becomes feedback on the prediction. It never trains a model.
        session.add(PredictionFeedback(prediction_id=detection.prediction_id, verdict="false_positive", note=note))


def set_status(session: Session, alert_id: uuid.UUID, status: str, note: str | None) -> Alert:
    alert = get_alert(session, alert_id, lock=True)
    _change(session, alert, status, note)
    session.commit()
    return alert


def start_investigating(session: Session, alert: Alert, case_id) -> None:
    """Linking an alert to a case moves it forward, but never reopens a decided alert."""
    if alert.status in ("new", "acknowledged"):
        _change(session, alert, "investigating", None, case_id)


def set_many(session: Session, alert_ids: list[uuid.UUID], status: str, note: str | None) -> dict[str, Any]:
    """All or nothing."""
    ids = list(dict.fromkeys(alert_ids))
    for alert_id in sorted(ids):  # A fixed order avoids deadlocks between two requests.
        _change(session, get_alert(session, alert_id, lock=True), status, note)
    session.commit()
    return {"updated": len(ids), "status": status}


def set_group_status(session: Session, group_id: uuid.UUID, status: str, note: str | None) -> dict[str, Any]:
    """Change every alert of a group for which the change is allowed."""
    get_group(session, group_id)
    allowed = [s for s, targets in TRANSITIONS.items() if status in targets]
    stmt = select(Alert.id).where(Alert.group_id == group_id, Alert.status.in_(allowed)).limit(MAX_BULK + 1)
    ids = list(session.scalars(stmt))
    if len(ids) > MAX_BULK:
        raise AppError("group_too_large", f"More than {MAX_BULK} alerts would change. Use smaller selections.", 422)
    if not ids:
        raise Conflict("nothing_to_change", f"No alert of this group can become {status}.")
    return set_many(session, ids, status, note)


def related_groups(session: Session, group: AlertGroup, limit: int = 20) -> list[AlertGroup]:
    """Other groups in the same context that share an address and lie close in time. Shown, never merged."""
    from datetime import timedelta

    addresses = [a for a in (group.src_ip, group.dst_ip) if a]
    if not addresses:
        return []
    gap = timedelta(seconds=policy.GROUP_GAP_SECONDS)
    G = AlertGroup
    stmt = select(G).where(
        G.id != group.id, G.capture_id.is_not_distinct_from(group.capture_id), G.session_id.is_not_distinct_from(group.session_id),
        or_(G.src_ip.in_(addresses), G.dst_ip.in_(addresses)),
        G.first_occurrence <= group.last_occurrence + gap, G.last_occurrence >= group.first_occurrence - gap)
    return list(session.scalars(stmt.order_by(G.first_occurrence).limit(limit)))


def filtered(status=None, severity=None, source=None, detection_type=None, address=None, model_version_id=None, rule_id=None, group_id=None,
             capture_id=None, session_id=None, time_from=None, time_to=None, search=None):
    from app.api.deps import like
    from app.models import DetectionRuleVersion

    D, stmt = DetectionEvent, select(Alert).join(DetectionEvent, Alert.detection_id == DetectionEvent.id)
    for column, value in ((Alert.status, status), (Alert.severity, severity), (D.source, source), (D.detection_type, detection_type),
                          (D.model_version_id, model_version_id), (Alert.group_id, group_id), (D.capture_id, capture_id), (D.session_id, session_id)):
        if value is not None:
            stmt = stmt.where(column == value)
    if rule_id:
        stmt = stmt.where(D.rule_version_id.in_(select(DetectionRuleVersion.id).where(DetectionRuleVersion.rule_id == rule_id)))
    if address:
        stmt = stmt.where(or_(D.src_ip == address, D.dst_ip == address))
    if time_from:
        stmt = stmt.where(Alert.occurred_at >= time_from)
    if time_to:
        stmt = stmt.where(Alert.occurred_at < time_to)
    if search:
        stmt = stmt.where(or_(Alert.title.ilike(like(search), escape="\\"), Alert.description.ilike(like(search), escape="\\")))
    return stmt
