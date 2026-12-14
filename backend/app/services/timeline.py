"""One chronological view over detections, alerts and analyst actions.

Detections and alerts are read from their own tables, so the timeline cannot disagree with them.
Every entry has two times:
  occurred_at   when the traffic happened; for analyst actions, when the action was taken
  recorded_at   when this platform processed or stored it
"""

from typing import Any

from sqlalchemy import String, case as sql_case, cast, func, literal, null, or_, select, union_all
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Session

from app.detection import policy
from app.models import ActivityEvent, Alert, Case, CaseLink, DetectionEvent

CATEGORIES = {
    "model_detection": "model", "anomaly_observation": "anomaly", "flow_rule_match": "flow_rule", "window_rule_match": "window_rule",
    "behaviour_observation": "behaviour", "traffic_statistic": "statistic",
}
ACTIVITY = ("alert", "rule", "investigation", "incident", "retention")
COLUMNS = ("category", "action", "title", "severity", "occurred_at", "recorded_at", "record_id", "case_id", "alert_id", "detection_id", "origin")
ALL = (*CATEGORIES, "alert_created", *(f"{a}_activity" for a in ACTIVITY))


def _row(*values):
    """One select per source. All have the same names, because any of them can be the first of the union."""
    return select(*(v.label(n) for v, n in zip(values, COLUMNS, strict=True)))


def read(session: Session, page: int, page_size: int, newest_first: bool = True, categories: list[str] | None = None, severity: str | None = None,
         minimum_severity: str | None = None, address: str | None = None, capture_id=None, session_id=None, case_id=None, time_from=None, time_to=None,
         include_replays: bool = False) -> dict[str, Any]:
    D, A, E = DetectionEvent, Alert, ActivityEvent
    wanted = set(categories or ALL)
    case_alerts = None
    if case_id:
        # An incident also shows its linked investigations.
        cases = select(literal(case_id, UUID)).union(select(CaseLink.investigation_id).where(CaseLink.case_id == case_id, CaseLink.investigation_id.is_not(None)))
        case_alerts = select(CaseLink.alert_id).where(CaseLink.case_id.in_(cases), CaseLink.alert_id.is_not(None))
        case_flows = select(CaseLink.flow_id).where(CaseLink.case_id.in_(cases), CaseLink.flow_id.is_not(None))

    def context(stmt):
        if capture_id:
            stmt = stmt.where(D.capture_id == capture_id)
        if session_id:
            stmt = stmt.where(D.session_id == session_id)
        elif not include_replays:
            stmt = stmt.where(D.origin != "replay")
        return stmt.where(or_(D.src_ip == address, D.dst_ip == address)) if address else stmt

    parts = []
    sources = [s for c, s in CATEGORIES.items() if c in wanted]
    if sources:
        names = {s: c for c, s in CATEGORIES.items()}
        stmt = context(_row(
            sql_case(names, value=D.source), literal("detected"), D.title, D.severity, D.occurred_at, D.created_at, cast(D.id, String),
            cast(null(), UUID), cast(null(), UUID), D.id, D.origin).where(D.source.in_(sources)))
        if case_id:
            stmt = stmt.where(or_(D.id.in_(select(A.detection_id).where(A.id.in_(case_alerts))), D.flow_id.in_(case_flows)))
        parts.append(stmt)
    if "alert_created" in wanted:
        stmt = context(_row(
            literal("alert_created"), literal("created"), A.title, A.severity, A.occurred_at, A.created_at, cast(A.id, String), cast(null(), UUID), A.id,
            A.detection_id, D.origin).join(D, A.detection_id == D.id))
        parts.append(stmt.where(A.id.in_(case_alerts)) if case_id else stmt)
    activity = [a for a in ACTIVITY if f"{a}_activity" in wanted]
    if activity:
        stmt = _row(E.category + "_activity", E.action, E.title, E.severity, E.created_at, E.created_at, cast(E.id, String), E.case_id, E.alert_id,
                      A.detection_id, cast(null(), String)).outerjoin(A, E.alert_id == A.id).where(E.category.in_(activity))
        if case_id:
            stmt = stmt.where(or_(E.case_id.in_(cases), E.alert_id.in_(case_alerts)))
        if address or capture_id or session_id:  # Only actions on alerts or cases about this traffic.
            about = context(select(A.id).join(D, A.detection_id == D.id))
            stmt = stmt.where(or_(E.alert_id.in_(about), E.case_id.in_(select(CaseLink.case_id).where(CaseLink.alert_id.in_(about)))))
        parts.append(stmt)
    if not parts:
        return {"items": [], "total": 0, "page": page, "page_size": page_size, "pages": 0}
    events = union_all(*parts).subquery()
    stmt = select(events)
    if severity:
        stmt = stmt.where(events.c.severity == severity)
    if minimum_severity:
        stmt = stmt.where(events.c.severity.in_(policy.ORDER[policy.rank(minimum_severity):]))
    if time_from:
        stmt = stmt.where(events.c.occurred_at >= time_from)
    if time_to:
        stmt = stmt.where(events.c.occurred_at < time_to)
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))
    order = (events.c.occurred_at, events.c.recorded_at, events.c.category, events.c.record_id)
    rows = session.execute(stmt.order_by(*(c.desc() if newest_first else c.asc() for c in order)).offset((page - 1) * page_size).limit(page_size)).mappings()
    items = [dict(r) for r in rows]
    references = {}
    if ids := {i["case_id"] for i in items if i["case_id"]}:
        references = {c.id: c.reference for c in session.scalars(select(Case).where(Case.id.in_(ids)))}
    for item in items:
        item["case_reference"] = references.get(item["case_id"])
        item["time_meaning"] = "analyst action" if item["category"].endswith("_activity") else "network traffic"
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": -(-total // page_size)}
