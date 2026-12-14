"""Rule workbench, detections, alerts and alert groups."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import AwareDatetime
from sqlalchemy import func, or_, select

from app.api.deps import Address, Db, Paging, like
from app.core.errors import AppError, Conflict, NotFound
from app.database.listing import paginate
from app.detection import builtin, flowframe, policy, rules
from app.detection.conditions import MAX_DEPTH, MAX_LEAVES, MAX_LIST, OPERATOR_HELP, describe_fields
from app.models import (
    ActivityEvent,
    Alert,
    AlertGroup,
    DetectionEvent,
    DetectionFlow,
    DetectionRule,
    DetectionRuleVersion,
    DetectionRun,
    Job,
    ModelVersion,
    NetworkFlow,
    RuleExecution,
)
from app.schemas.api import JobOut, Page
from app.schemas.soc import (
    ActivityOut,
    AlertOut,
    AlertsStatusIn,
    AlertStatus,
    AlertStatusIn,
    BulkResult,
    DetectionDetail,
    DetectionRunIn,
    DetectionRunOut,
    DetectionRunSummary,
    DetectionSource,
    DetectionSummary,
    ExecutionOut,
    GroupDetail,
    GroupOut,
    Origin,
    RuleDefinitionIn,
    RuleEdit,
    RuleIn,
    RuleOut,
    RuleReference,
    RuleStatusIn,
    RuleSummary,
    RuleTestIn,
    Severity,
)
from app.services import alerts as alert_service
from app.services import captures, jobs, monitoring
from app.services import rules as rule_service

router = APIRouter()
rule_routes = APIRouter(prefix="/rules", tags=["Detection rules"])
detection_routes = APIRouter(prefix="/detections", tags=["Detections"])
alert_routes = APIRouter(prefix="/alerts", tags=["Alerts"])
group_routes = APIRouter(prefix="/alert-groups", tags=["Alerts"])


# ---------------------------------------------------------------- rules

@rule_routes.get("/fields", summary="Fields, operators and limits for rule editors")
def read_fields() -> dict[str, Any]:
    return {
        "fields": describe_fields(flowframe.FLOW_FIELDS), "operators": OPERATOR_HELP, "window": rules.LIMITS,
        "limits": {"depth": MAX_DEPTH, "conditions": MAX_LEAVES, "list_values": MAX_LIST, "test_flows": rule_service.TEST_FLOW_LIMIT},
        "transitions": {k: sorted(v) for k, v in rule_service.TRANSITIONS.items()},
        "missing_values": "A comparison with an unavailable value is undetermined. It never matches and is counted separately.",
        "examples": {
            "flow": {"kind": "flow", "match": {"all": [{"field": "protocol", "op": "eq", "value": "TCP"}, {"field": "dst_port", "op": "in", "value": [22, 23]}]}},
            "window": {"kind": "window", "filter": {"field": "dst_port", "op": "eq", "value": 22}, "group_by": ["src_ip", "dst_ip"], "window_seconds": 60,
                       "step_seconds": None, "conditions": [{"metric": "count", "op": "gte", "value": 20}]},
        },
    }


@rule_routes.post("/validate", summary="Check a definition without saving it")
def validate_rule(body: RuleDefinitionIn) -> dict[str, Any]:
    """An invalid definition is answered with status 422 and the reasons."""
    rule = rules.parse(body.definition)
    return {"valid": True, "definition": rules.canonical(rule), "fields_used": rules.fields_used(rule)}


@rule_routes.post("/tests", status_code=201, response_model=DetectionRunOut, summary="Dry run on stored flows")
def test_rules(db: Db, body: RuleTestIn):
    """Compares up to five versions, drafts or thresholds. Creates neither detections nor alerts."""
    return rule_service.test(db, [c.model_dump() for c in body.candidates], body.selection.model_dump())


@rule_routes.get("/tests", response_model=Page[DetectionRunSummary], summary="Earlier dry runs")
def list_tests(db: Db, paging: Paging):
    return paginate(db, select(DetectionRun).where(DetectionRun.origin == "rule_test"), paging, {"created_at": DetectionRun.created_at}, "created_at")


@rule_routes.get("/tests/{run_id}", response_model=DetectionRunOut)
def read_test(db: Db, run_id: uuid.UUID):
    run = db.get(DetectionRun, run_id)
    if run is None or run.origin != "rule_test":
        raise NotFound("Rule test", run_id)
    return run


@rule_routes.get("", response_model=Page[RuleSummary])
def list_rules(db: Db, paging: Paging, kind: Literal["flow", "window"] | None = None,
               status: Literal["draft", "enabled", "disabled", "archived"] | None = None, search: Annotated[str | None, Query(max_length=120)] = None):
    stmt = select(DetectionRule)
    if kind:
        stmt = stmt.where(DetectionRule.kind == kind)
    if status:
        stmt = stmt.where(DetectionRule.status == status)
    if search:
        stmt = stmt.where(DetectionRule.name.ilike(like(search), escape="\\"))
    return paginate(db, stmt, paging, {"updated_at": DetectionRule.updated_at, "created_at": DetectionRule.created_at, "name": DetectionRule.name}, "updated_at")


@rule_routes.post("", status_code=201, response_model=RuleOut, summary="Create a rule as a draft")
def create_rule(db: Db, body: RuleIn):
    return rule_service.create(db, body.name, body.description, body.severity, body.definition, body.change_note)


@rule_routes.get("/{rule_id}", response_model=RuleOut)
def read_rule(db: Db, rule_id: uuid.UUID):
    return rule_service.get_rule(db, rule_id)


@rule_routes.patch("/{rule_id}", response_model=RuleOut, summary="Edit a rule; content changes add a version")
def edit_rule(db: Db, rule_id: uuid.UUID, body: RuleEdit):
    return rule_service.edit(db, rule_id, body.model_dump(exclude_unset=True))


@rule_routes.delete("/{rule_id}", status_code=204, summary="Delete a rule that never detected anything")
def delete_rule(db: Db, rule_id: uuid.UUID):
    rule_service.delete(db, rule_id)


@rule_routes.post("/{rule_id}/status", response_model=RuleOut, summary="Enable, disable, archive or restore")
def set_rule_status(db: Db, rule_id: uuid.UUID, body: RuleStatusIn):
    """Applies to analyses and live sessions that start afterwards. "disabled" restores an archived rule."""
    return rule_service.set_status(db, rule_id, body.status)


@rule_routes.post("/{rule_id}/versions/{version}/restore", response_model=RuleOut, summary="Make an earlier version current")
def restore_rule_version(db: Db, rule_id: uuid.UUID, version: int):
    return rule_service.restore_version(db, rule_id, version)


@rule_routes.get("/{rule_id}/history", response_model=Page[ActivityOut])
def rule_history(db: Db, rule_id: uuid.UUID, paging: Paging):
    rule_service.get_rule(db, rule_id)
    return paginate(db, select(ActivityEvent).where(ActivityEvent.rule_id == rule_id), paging, {"created_at": ActivityEvent.created_at}, "created_at")


@rule_routes.get("/{rule_id}/executions", response_model=Page[ExecutionOut], summary="What the rule did in each run, including dry runs")
def rule_executions(db: Db, rule_id: uuid.UUID, paging: Paging):
    rule = rule_service.get_rule(db, rule_id)
    stmt = select(RuleExecution).where(RuleExecution.rule_version_id.in_([v.id for v in rule.versions]))
    return paginate(db, stmt, paging, {"created_at": RuleExecution.created_at, "matches": RuleExecution.matches}, "created_at")


# ---------------------------------------------------------------- detections

@detection_routes.get("/policy", summary="Severity policy, alert creation and grouping")
def read_policy() -> dict[str, Any]:
    return {**policy.describe(), "builtin_checks": builtin.catalogue()}


@detection_routes.get("/runs", response_model=Page[DetectionRunSummary], summary="Engine runs on captures, replays and live sessions")
def list_detection_runs(db: Db, paging: Paging, origin: Origin | None = None, capture_id: uuid.UUID | None = None, session_id: uuid.UUID | None = None):
    R = DetectionRun
    stmt = select(R).where(R.origin == origin if origin else R.origin != "rule_test")
    if capture_id:
        stmt = stmt.where(R.capture_id == capture_id)
    if session_id:
        stmt = stmt.where(R.session_id == session_id)
    return paginate(db, stmt, paging, {"created_at": R.created_at}, "created_at")


@detection_routes.post("/runs", status_code=202, response_model=JobOut, summary="Apply the current rules to stored flows")
def start_detection_run(db: Db, body: DetectionRunIn):
    """Keeps earlier detections. Known detections are updated and never raise a second alert."""
    if (body.capture_id is None) == (body.session_id is None):
        raise AppError("one_source", "Choose either a capture or a session.", 422)
    if body.capture_id:
        status = captures.get_capture(db, body.capture_id).status
    else:
        status = monitoring.get_session(db, body.session_id).status
    if status not in ("ready", "completed", "stopped"):
        raise Conflict("not_finished", "The source must be processed completely first.", {"status": status})
    payload = {k: str(v) for k, v in body.model_dump().items() if v}
    if db.scalar(select(Job.id).where(Job.type == "detection_run", Job.status.in_(jobs.ACTIVE), Job.payload == payload).limit(1)):
        raise Conflict("already_running", "The rules are already being applied to this source.")
    job = jobs.enqueue(db, "detection_run", payload)
    db.commit()
    return job


@detection_routes.get("/runs/{run_id}", response_model=DetectionRunOut)
def read_detection_run(db: Db, run_id: uuid.UUID):
    run = db.get(DetectionRun, run_id)
    if run is None:
        raise NotFound("Detection run", run_id)
    return run


@detection_routes.get("", response_model=Page[DetectionSummary])
def list_detections(
    db: Db, paging: Paging, source: DetectionSource | None = None, severity: Severity | None = None, origin: Origin | None = None,
    detection_type: Annotated[str | None, Query(max_length=120)] = None, address: Address = None, capture_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None, flow_id: int | None = None, time_from: AwareDatetime | None = None, time_to: AwareDatetime | None = None,
):
    """Without origin or session_id, detections of replays are left out because they repeat their capture."""
    D = DetectionEvent
    stmt = select(D)
    for column, value in ((D.source, source), (D.severity, severity), (D.origin, origin), (D.detection_type, detection_type), (D.session_id, session_id)):
        if value is not None:
            stmt = stmt.where(column == value)
    if origin is None and session_id is None:
        stmt = stmt.where(D.origin != "replay")
    if capture_id:
        stmt = stmt.where(D.capture_id == capture_id)
    if address:
        stmt = stmt.where(or_(D.src_ip == address, D.dst_ip == address))
    if flow_id is not None:
        stmt = stmt.where(or_(D.flow_id == flow_id, D.id.in_(select(DetectionFlow.detection_id).where(DetectionFlow.flow_id == flow_id))))
    if time_from:
        stmt = stmt.where(D.occurred_at >= time_from)
    if time_to:
        stmt = stmt.where(D.occurred_at < time_to)
    sortable = {"occurred_at": D.occurred_at, "created_at": D.created_at, "severity": alert_service.severity_order(D.severity), "confidence": D.confidence}
    return paginate(db, stmt, paging, sortable, "occurred_at")


@detection_routes.get("/{detection_id}", response_model=DetectionDetail, summary="A detection with its detector and supporting flows")
def read_detection(db: Db, detection_id: int):
    detection = db.get(DetectionEvent, detection_id)
    if detection is None:
        raise NotFound("Detection", detection_id)
    F = NetworkFlow
    linked = select(DetectionFlow.flow_id).where(DetectionFlow.detection_id == detection.id)
    version = db.get(DetectionRuleVersion, detection.rule_version_id) if detection.rule_version_id else None
    return {
        "detection": detection,
        "model": db.get(ModelVersion, detection.model_version_id) if detection.model_version_id else None,
        "rule": RuleReference(rule_id=version.rule_id, name=version.rule.name, version=version.version, content_hash=version.content_hash,
                              definition=version.definition) if version else None,
        "flows": db.scalars(select(F).where(or_(F.id == detection.flow_id, F.id.in_(linked))).order_by(F.started_at, F.id)).all(),
        "alert_id": db.scalar(select(Alert.id).where(Alert.detection_id == detection.id)),
    }


# ---------------------------------------------------------------- alerts

@alert_routes.get("", response_model=Page[AlertOut])
def list_alerts(
    db: Db, paging: Paging, status: AlertStatus | None = None, severity: Severity | None = None, source: DetectionSource | None = None,
    detection_type: Annotated[str | None, Query(max_length=120)] = None, address: Address = None, model_version_id: uuid.UUID | None = None,
    rule_id: uuid.UUID | None = None, group_id: uuid.UUID | None = None, capture_id: uuid.UUID | None = None, session_id: uuid.UUID | None = None,
    time_from: AwareDatetime | None = None, time_to: AwareDatetime | None = None, search: Annotated[str | None, Query(max_length=200)] = None,
):
    stmt = alert_service.filtered(status, severity, source, detection_type, address, model_version_id, rule_id, group_id, capture_id, session_id,
                                  time_from, time_to, search)
    sortable = {"occurred_at": Alert.occurred_at, "created_at": Alert.created_at, "updated_at": Alert.updated_at,
                "severity": alert_service.severity_order(Alert.severity), "status": Alert.status}
    return paginate(db, stmt, paging, sortable, "occurred_at")


@alert_routes.post("/status", response_model=BulkResult, summary="Change several alerts together, all or none")
def set_alerts_status(db: Db, body: AlertsStatusIn):
    return alert_service.set_many(db, body.alert_ids, body.status, body.note)


@alert_routes.get("/{alert_id}", response_model=AlertOut)
def read_alert(db: Db, alert_id: uuid.UUID):
    return alert_service.get_alert(db, alert_id)


@alert_routes.post("/{alert_id}/status", response_model=AlertOut, summary="Acknowledge, investigate, resolve or mark as false positive")
def set_alert_status(db: Db, alert_id: uuid.UUID, body: AlertStatusIn):
    return alert_service.set_status(db, alert_id, body.status, body.note)


@alert_routes.get("/{alert_id}/history", response_model=list[ActivityOut])
def alert_history(db: Db, alert_id: uuid.UUID):
    alert_service.get_alert(db, alert_id)
    return db.scalars(select(ActivityEvent).where(ActivityEvent.alert_id == alert_id).order_by(ActivityEvent.id)).all()


@group_routes.get("", response_model=Page[GroupOut], summary="Related alerts with first and last occurrence and count")
def list_groups(db: Db, paging: Paging, severity: Severity | None = None, source: DetectionSource | None = None, address: Address = None,
                capture_id: uuid.UUID | None = None, session_id: uuid.UUID | None = None,
                status: Annotated[AlertStatus | None, Query(description="Groups with at least one alert in this state")] = None):
    G = AlertGroup
    stmt = select(G)
    for column, value in ((G.severity, severity), (G.source, source), (G.capture_id, capture_id), (G.session_id, session_id)):
        if value is not None:
            stmt = stmt.where(column == value)
    if address:
        stmt = stmt.where(or_(G.src_ip == address, G.dst_ip == address))
    if status:
        stmt = stmt.where(G.id.in_(select(Alert.group_id).where(Alert.status == status)))
    sortable = {"last_occurrence": G.last_occurrence, "first_occurrence": G.first_occurrence, "alert_count": G.alert_count,
                "severity": alert_service.severity_order(G.severity)}
    return paginate(db, stmt, paging, sortable, "last_occurrence")


@group_routes.get("/{group_id}", response_model=GroupDetail)
def read_group(db: Db, group_id: uuid.UUID):
    group = alert_service.get_group(db, group_id)
    counts = db.execute(select(Alert.status, func.count()).where(Alert.group_id == group_id).group_by(Alert.status)).all()
    return {**GroupOut.model_validate(group).model_dump(), "alerts_by_status": dict(map(tuple, counts)),
            "related_groups": alert_service.related_groups(db, group)}


@group_routes.post("/{group_id}/status", response_model=BulkResult, summary="Change every alert of the group that allows it")
def set_group_status(db: Db, group_id: uuid.UUID, body: AlertStatusIn):
    return alert_service.set_group_status(db, group_id, body.status, body.note)


for part in (rule_routes, detection_routes, alert_routes, group_routes):
    router.include_router(part)
