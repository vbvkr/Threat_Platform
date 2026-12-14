"""Structured threat hunting. Queries use fixed fields and operators; every value is a bound parameter."""

import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.database.listing import PageParams, paginate
from app.detection.conditions import Condition, FieldSpec, compile_sql, validate
from app.detection.flowframe import FLAG, FLOW_FIELDS, sql_column
from app.models import (
    Alert,
    AnomalyResult,
    Case,
    CaseLink,
    DetectionEvent,
    DetectionFlow,
    Host,
    HostObservation,
    InferenceRun,
    NetworkFlow,
    Prediction,
    SavedSearch,
    SearchExecution,
)
from app.services import alerts as alert_service
from app.services import assets
from app.services.alerts import operational, severity_order

MAX_EXPORT = 50_000
F, D, A, H = NetworkFlow, DetectionEvent, Alert, Host


class HuntQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entity: Literal["flows", "detections", "alerts", "hosts"]
    where: Condition | None = None
    include_replays: bool = Field(False, description="Replays repeat traffic of their capture")
    sort: str | None = Field(None, max_length=50)
    order: Literal["asc", "desc"] = "desc"


def _prediction_exists(inner):
    """The prediction made when the flow was first analysed; later re-analyses are separate results."""
    return exists().where(Prediction.flow_id == F.id, Prediction.run_id == InferenceRun.id, InferenceRun.source != "reanalysis", inner)


def _flow_detection(inner):
    direct = exists().where(D.flow_id == F.id, inner)
    return or_(direct, exists().where(DetectionFlow.flow_id == F.id, DetectionFlow.detection_id == D.id, inner))


def _host_detection(inner):
    same = D.capture_id.is_not_distinct_from(H.capture_id) & D.session_id.is_not_distinct_from(H.session_id)
    return exists().where(same, or_(D.src_ip == H.ip, D.dst_ip == H.ip), inner)


def _flow_column(name: str):
    if not name.startswith(FLAG):
        return sql_column(name)
    # Stored flag counts leave out zeros. Protocols without flags have no counts at all and stay missing.
    count = F.observations["tcp_flags"][name.removeprefix(FLAG)].as_integer()
    return case((F.observations.has_key("tcp_flags"), func.coalesce(count, 0)))


_CONTEXT = {"capture_id": "Capture the record comes from", "session_id": "Replay or live session"}
P, N = Prediction, AnomalyResult
FIELDS: dict[str, dict[str, FieldSpec]] = {
    "flows": {
        **{n: FieldSpec(s.kind, s.description, _flow_column(n)) for n, s in FLOW_FIELDS.items()},
        "ip": FieldSpec("ip", "Source or destination address", either=(F.src_ip, F.dst_ip)),
        "port": FieldSpec("number", "Source or destination port", either=(F.src_port, F.dst_port)),
        "started_at": FieldSpec("time", "Start of the flow", F.started_at),
        "capture_id": FieldSpec("id", _CONTEXT["capture_id"], F.capture_id), "session_id": FieldSpec("id", _CONTEXT["session_id"], F.session_id),
        "not_scored_reason": FieldSpec("text", "Why no model scored the flow", F.not_scored_reason),
        "service_hint": FieldSpec("text", "Usual service of the port; not verified", F.observations["service_hint_from_port"].as_string()),
        "predicted": FieldSpec("text", "Class predicted in the original analysis", P.predicted, _prediction_exists),
        "confidence": FieldSpec("number", "Confidence of that prediction", P.confidence, _prediction_exists),
        "model_version_id": FieldSpec("id", "Model of that prediction", P.model_version_id, _prediction_exists),
        "is_anomaly": FieldSpec("bool", "Flagged by an anomaly detector", N.is_anomaly, lambda i: exists().where(N.flow_id == F.id, i)),
        "detection_source": FieldSpec("text", "Kind of detector that reported the flow", D.source, _flow_detection),
        "detection_type": FieldSpec("text", "Attack class, rule or check", D.detection_type, _flow_detection),
        "severity": FieldSpec("text", "Severity of a detection on the flow", D.severity, _flow_detection),
    },
    "detections": {
        "source": FieldSpec("text", "model, anomaly, flow_rule, window_rule, behaviour or statistic", D.source),
        "detection_type": FieldSpec("search", "Attack class, rule or check", D.detection_type),
        "title": FieldSpec("search", "Title", D.title), "severity": FieldSpec("text", "Severity", D.severity),
        "confidence": FieldSpec("number", "Classifier confidence; missing for other sources", D.confidence),
        "score": FieldSpec("number", "Anomaly score or measured rule value", D.score),
        "src_ip": FieldSpec("ip", "Source address", D.src_ip), "dst_ip": FieldSpec("ip", "Destination address", D.dst_ip),
        "ip": FieldSpec("ip", "Source or destination address", either=(D.src_ip, D.dst_ip)), "dst_port": FieldSpec("number", "Destination port", D.dst_port),
        "protocol": FieldSpec("text", "Protocol", D.protocol), "model_version_id": FieldSpec("id", "Model or detector version", D.model_version_id),
        "rule_version_id": FieldSpec("id", "Rule version", D.rule_version_id), "origin": FieldSpec("text", "capture, live or replay", D.origin),
        "capture_id": FieldSpec("id", _CONTEXT["capture_id"], D.capture_id), "session_id": FieldSpec("id", _CONTEXT["session_id"], D.session_id),
        "occurred_at": FieldSpec("time", "Time of the traffic", D.occurred_at), "created_at": FieldSpec("time", "Time of processing", D.created_at),
    },
    "hosts": {
        "ip": FieldSpec("ip", "Address", H.ip),
        "capture_id": FieldSpec("id", _CONTEXT["capture_id"], H.capture_id), "session_id": FieldSpec("id", "Live session", H.session_id),
        "first_seen": FieldSpec("time", "First packet or flow", H.first_seen), "last_seen": FieldSpec("time", "Last packet or flow", H.last_seen),
        "flows_as_source": FieldSpec("number", "Flows that the host started", H.flows_as_source),
        "flows_as_destination": FieldSpec("number", "Flows that the host received", H.flows_as_destination),
        "wire_bytes": FieldSpec("number", "Bytes of all its flows", H.wire_bytes),
        "mac": FieldSpec("search", "Observed MAC address", HostObservation.value,
                         lambda i: exists().where(HostObservation.host_id == H.id, HostObservation.kind == "mac", i)),
        "hostname": FieldSpec("search", "Observed name", HostObservation.value,
                              lambda i: exists().where(HostObservation.host_id == H.id, HostObservation.kind == "hostname", i)),
        "detection_source": FieldSpec("text", "Kind of detector that reported the host", D.source, _host_detection),
        "detection_type": FieldSpec("text", "Attack class, rule or check", D.detection_type, _host_detection),
        "severity": FieldSpec("text", "Severity of a detection", D.severity, _host_detection),
    },
}
FIELDS["alerts"] = {
    **FIELDS["detections"], "status": FieldSpec("text", "new, acknowledged, investigating, resolved or false_positive", A.status),
    "severity": FieldSpec("text", "Severity", A.severity), "title": FieldSpec("search", "Title", A.title),
    "group_id": FieldSpec("id", "Alert group", A.group_id),
    "in_case": FieldSpec("id", "Investigation or incident that contains the alert", CaseLink.case_id, lambda i: exists().where(CaseLink.alert_id == A.id, i)),
}
SORTS = {
    "flows": {"started_at": F.started_at, "duration_seconds": F.duration_us, "wire_bytes": F.wire_bytes, "total_packets": F.fwd_packets + F.bwd_packets},
    "detections": {"occurred_at": D.occurred_at, "created_at": D.created_at, "severity": severity_order(D.severity), "confidence": D.confidence},
    "alerts": {"occurred_at": A.occurred_at, "created_at": A.created_at, "severity": severity_order(A.severity)},
    "hosts": {"last_seen": H.last_seen, "first_seen": H.first_seen, "wire_bytes": H.wire_bytes, "flows_as_source": H.flows_as_source},
}
ENTITIES = {"flows": F, "detections": D, "alerts": A, "hosts": H}


def statement(query: HuntQuery):
    """Check the query against the fixed field list and build its SQL."""
    entity, fields = ENTITIES[query.entity], FIELDS[query.entity]
    stmt = select(entity)
    if query.entity == "alerts":
        stmt = stmt.join(D, A.detection_id == D.id)
    if not query.include_replays:
        if query.entity == "flows":
            stmt = stmt.where(operational())
        elif query.entity == "detections":
            stmt = stmt.where(D.origin != "replay")
    if query.where is not None:
        validate(query.where, fields)
        stmt = stmt.where(compile_sql(query.where, fields))
    return stmt


def ordering(query: HuntQuery) -> tuple[dict[str, Any], str]:
    allowed = SORTS[query.entity]
    if query.sort and query.sort not in allowed:
        raise AppError("invalid_sort", f"Cannot sort by '{query.sort}'.", 422, {"allowed": sorted(allowed)})
    return allowed, next(iter(allowed))


def run(session: Session, query: HuntQuery, page: int, page_size: int, saved_search_id: uuid.UUID | None = None) -> dict[str, Any]:
    begin = time.perf_counter()
    stmt, (allowed, default) = statement(query), ordering(query)
    result = paginate(session, stmt, PageParams(page, page_size, query.sort, query.order), allowed, default)
    elapsed = round(1000 * (time.perf_counter() - begin), 2)
    if page == 1:  # Turning pages is not a new search.
        session.add(SearchExecution(saved_search_id=saved_search_id, query=dump(query), total=result["total"], milliseconds=elapsed))
        session.commit()
    return {**result, "entity": query.entity, "milliseconds": elapsed}


def dump(query: HuntQuery) -> dict[str, Any]:
    return query.model_dump(mode="json", by_alias=True)


def export_rows(session: Session, query: HuntQuery) -> tuple[list[Any], bool]:
    """At most MAX_EXPORT records, and whether more exist."""
    allowed, default = ordering(query)
    column = allowed[query.sort or default]
    stmt = statement(query).order_by((column.asc() if query.order == "asc" else column.desc()).nulls_last(), ENTITIES[query.entity].id)
    rows = list(session.scalars(stmt.limit(MAX_EXPORT + 1)))
    return rows[:MAX_EXPORT], len(rows) > MAX_EXPORT


# ---------------------------------------------------------------- saved searches

def get_saved(session: Session, search_id: uuid.UUID) -> SavedSearch:
    saved = session.get(SavedSearch, search_id)
    if saved is None:
        raise NotFound("Saved search", search_id)
    return saved


def save(session: Session, name: str, description: str, query: HuntQuery, search_id: uuid.UUID | None = None) -> SavedSearch:
    statement(query), ordering(query)
    saved = get_saved(session, search_id) if search_id else SavedSearch()
    saved.name, saved.description, saved.query = name, description, dump(query)
    session.add(saved)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("name_in_use", "Another saved search already has this name.") from exc
    return saved


# ---------------------------------------------------------------- connected records

def connections(session: Session, start: str, record_id: Any, limit: int = 50) -> dict[str, Any]:
    """Host -> flows -> predictions -> detections -> alerts -> cases as graph elements around one record."""
    flows: dict[int, F] = {}
    detections: dict[int, D] = {}
    hosts: dict[int, H] = {}
    cut: list[str] = []

    def take(kind: str, stmt, target: dict) -> None:
        rows = list(session.scalars(stmt.limit(limit + 1)))
        if len(rows) > limit:
            cut.append(kind)
        target.update({r.id: r for r in rows[:limit]})

    if start == "host":
        host = assets.get_host(session, record_id)
        hosts[host.id] = host
        take("detections", assets.detections_of(host).order_by(severity_order(D.severity).desc(), D.occurred_at.desc()), detections)
        take("flows", assets.flows_of(host).order_by(F.id.in_([d.flow_id for d in detections.values() if d.flow_id]).desc(), F.started_at.desc()), flows)
    elif start == "flow":
        flow = session.get(F, record_id)
        if flow is None:
            raise NotFound("Flow", record_id)
        flows[flow.id] = flow
        take("detections", select(D).where(or_(D.flow_id == flow.id, D.id.in_(select(DetectionFlow.detection_id).where(DetectionFlow.flow_id == flow.id)))).order_by(D.id), detections)
    elif start == "alert":
        detection = alert_service.get_alert(session, record_id).detection
        detections[detection.id] = detection
    else:
        found = session.get(Case, record_id)
        if found is None or found.kind != start:
            raise NotFound(start.capitalize(), record_id)
        links = session.scalars(select(CaseLink).where(CaseLink.case_id == record_id)).all()
        take("detections", select(D).join(A, A.detection_id == D.id).where(A.id.in_([x.alert_id for x in links if x.alert_id])).order_by(D.occurred_at), detections)
        take("flows", select(F).where(F.id.in_([x.flow_id for x in links if x.flow_id])).order_by(F.started_at), flows)
        hosts |= {h.id: h for h in session.scalars(select(H).where(H.id.in_([x.host_id for x in links if x.host_id])).limit(limit))}
    supporting = session.execute(select(DetectionFlow.detection_id, DetectionFlow.flow_id).where(DetectionFlow.detection_id.in_(detections)).order_by(
        DetectionFlow.detection_id, DetectionFlow.flow_id).limit(limit * 10)).all()
    wanted = {d.flow_id for d in detections.values() if d.flow_id} | {f for _, f in supporting}
    if missing := sorted(wanted - set(flows))[: max(0, limit - len(flows))]:
        flows |= {f.id: f for f in session.scalars(select(F).where(F.id.in_(missing)))}
    if wanted - set(flows) and "flows" not in cut:
        cut.append("flows")
    for flow in flows.values():  # The inventory entries of the flow's two addresses in the same context.
        if len(hosts) < limit:
            owner = H.session_id == flow.session_id if flow.session_id else (H.capture_id == flow.capture_id)
            hosts |= {h.id: h for h in session.scalars(select(H).where(owner, H.ip.in_([flow.src_ip, flow.dst_ip])))}
    predictions = session.scalars(select(Prediction).join(InferenceRun, Prediction.run_id == InferenceRun.id).where(
        Prediction.flow_id.in_(flows), InferenceRun.source != "reanalysis")).all()
    alerts = session.scalars(select(A).where(A.detection_id.in_(detections))).all()
    case_links = session.scalars(select(CaseLink).where(or_(
        CaseLink.alert_id.in_([a.id for a in alerts]), CaseLink.flow_id.in_(flows), CaseLink.host_id.in_(hosts)))).all()
    cases = session.scalars(select(Case).where(Case.id.in_({x.case_id for x in case_links}))).all()

    nodes = [_node("host", h.id, h.ip, first_seen=h.first_seen, last_seen=h.last_seen) for h in hosts.values()]
    nodes += [_node("flow", f.id, f"{f.src_ip} to {f.dst_ip}" + (f":{f.dst_port}" if f.dst_port is not None else ""), protocol=f.protocol, started_at=f.started_at) for f in flows.values()]
    nodes += [_node("prediction", p.id, p.predicted, confidence=p.confidence, model_version_id=p.model_version_id) for p in predictions]
    nodes += [_node("detection", d.id, d.title, source=d.source, severity=d.severity, occurred_at=d.occurred_at) for d in detections.values()]
    nodes += [_node("alert", a.id, a.title, severity=a.severity, status=a.status) for a in alerts]
    nodes += [_node(c.kind, c.id, f"{c.reference} {c.title}", severity=c.severity, status=c.status) for c in cases]
    kinds = {c.id: c.kind for c in cases}
    edges = []
    for f in flows.values():
        for h in hosts.values():
            if (h.session_id == f.session_id if f.session_id else h.capture_id == f.capture_id):
                if h.ip == f.src_ip:
                    edges.append(_edge("host", h.id, "flow", f.id, "source of"))
                if h.ip == f.dst_ip:
                    edges.append(_edge("host", h.id, "flow", f.id, "destination of"))
    edges += [_edge("flow", p.flow_id, "prediction", p.id, "scored as") for p in predictions]
    edges += [_edge("prediction", d.prediction_id, "detection", d.id, "reported as") for d in detections.values() if d.prediction_id in {p.id for p in predictions}]
    edges += [_edge("flow", d.flow_id, "detection", d.id, "detected by") for d in detections.values() if d.flow_id in flows and not d.prediction_id]
    edges += [_edge("flow", f, "detection", d, "supports") for d, f in supporting if f in flows]
    edges += [_edge("detection", a.detection_id, "alert", a.id, "raised") for a in alerts]
    for x in case_links:
        if x.kind != "investigation":
            edges.append(_edge(x.kind, getattr(x, f"{x.kind}_id"), kinds[x.case_id], x.case_id, "part of"))
    return {"start": {"kind": start, "id": record_id}, "elements": {"nodes": nodes, "edges": edges}, "limit_per_kind": limit, "truncated": sorted(cut)}


def _node(kind: str, record_id, label: str, **facts) -> dict:
    return {"data": {"id": f"{kind}:{record_id}", "kind": kind, "record_id": str(record_id), "label": label, **facts}}


def _edge(kind_a, a, kind_b, b, label) -> dict:
    return {"data": {"id": f"{kind_a}:{a}-{kind_b}:{b}-{label}", "source": f"{kind_a}:{a}", "target": f"{kind_b}:{b}", "label": label}}
