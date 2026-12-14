"""The rule workbench: versioned rules, their states and tests that never create alerts."""

import time
import uuid
from typing import Any

import pandas as pd
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.detection import flowframe, rules
from app.detection.conditions import validate
from app.models import DetectionEvent, DetectionRule, DetectionRuleVersion, DetectionRun, MonitoringSession, NetworkFlow, RuleExecution
from app.services.activity import record

TEST_FLOW_LIMIT, SHOWN_MATCHES = 200_000, 200
TRANSITIONS = {
    "draft": {"enabled", "archived"}, "enabled": {"disabled", "archived"},
    "disabled": {"enabled", "archived"}, "archived": {"disabled"},
}


def get_rule(session: Session, rule_id: uuid.UUID, lock: bool = False) -> DetectionRule:
    rule = session.get(DetectionRule, rule_id, with_for_update=lock or None, populate_existing=lock)
    if rule is None:
        raise NotFound("Rule", rule_id)
    return rule


def get_version(session: Session, rule_id: uuid.UUID, number: int | None) -> DetectionRuleVersion:
    rule = get_rule(session, rule_id)
    version = next((v for v in rule.versions if v.version == (number or rule.current_version)), None)
    if version is None:
        raise NotFound("Rule version", number)
    return version


def _commit(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("name_in_use", "Another rule already has this name.") from exc


def create(session: Session, name: str, description: str, severity: str, definition: dict, note: str | None) -> DetectionRule:
    parsed = rules.parse(definition)
    canonical = rules.canonical(parsed)
    rule = DetectionRule(name=name, kind=parsed.kind, versions=[DetectionRuleVersion(
        version=1, description=description, severity=severity, definition=canonical,
        content_hash=rules.content_hash(severity, canonical), change_note=note)])
    session.add(rule)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict("name_in_use", "Another rule already has this name.") from exc
    record(session, "rule", "created", f"Rule '{name}' created", rule_id=rule.id, severity=severity)
    _commit(session)
    return rule


def edit(session: Session, rule_id: uuid.UUID, changes: dict[str, Any]) -> DetectionRule:
    """Renaming changes the rule. Any other change adds a version; earlier versions stay as they are."""
    rule = get_rule(session, rule_id, lock=True)
    if rule.status == "archived":
        raise Conflict("rule_archived", "Restore the rule before editing it.")
    current = rule.current
    if (name := changes.get("name")) and name != rule.name:
        record(session, "rule", "renamed", f"Rule '{rule.name}' renamed to '{name}'", rule_id=rule.id)
        rule.name = name
    parsed = rules.parse(changes.get("definition") or current.definition)
    if parsed.kind != rule.kind:
        raise AppError("kind_fixed", f"This is a {rule.kind} rule. Create a new rule for another kind.", 422)
    values = {"description": changes.get("description"), "severity": changes.get("severity")}
    values = {k: getattr(current, k) if v is None else v for k, v in values.items()}
    canonical = rules.canonical(parsed)
    digest = rules.content_hash(values["severity"], canonical)
    if digest != current.content_hash or values["description"] != current.description:
        number = max(v.version for v in rule.versions) + 1
        rule.versions.append(DetectionRuleVersion(version=number, definition=canonical, content_hash=digest, change_note=changes.get("change_note"), **values))
        rule.current_version = number
        record(session, "rule", "version_added", f"Rule '{rule.name}' version {number}", rule_id=rule.id, severity=values["severity"],
               details={"version": number, "change_note": changes.get("change_note")})
    _commit(session)
    return rule


def restore_version(session: Session, rule_id: uuid.UUID, number: int) -> DetectionRule:
    """Make an earlier version current again. It is not copied, so detections keep naming the same version."""
    rule = get_rule(session, rule_id, lock=True)
    version = get_version(session, rule_id, number)
    if rule.status == "archived":
        raise Conflict("rule_archived", "Restore the rule before changing its version.")
    if rule.current_version != version.version:
        rule.current_version = version.version
        record(session, "rule", "version_restored", f"Rule '{rule.name}' back to version {number}", rule_id=rule.id, details={"version": number})
    session.commit()
    return rule


def set_status(session: Session, rule_id: uuid.UUID, status: str) -> DetectionRule:
    rule = get_rule(session, rule_id, lock=True)
    if status not in TRANSITIONS[rule.status]:
        raise Conflict("invalid_transition", f"A rule that is {rule.status} cannot become {status}.", {"allowed": sorted(TRANSITIONS[rule.status])})
    rules.parse(rule.current.definition)  # Stored definitions must still be valid when they go into use.
    record(session, "rule", status, f"Rule '{rule.name}' {status}", rule_id=rule.id, details={"from": rule.status, "version": rule.current_version})
    rule.status = status
    session.commit()
    return rule


def delete(session: Session, rule_id: uuid.UUID) -> None:
    """Only rules that never detected anything can be deleted. Others are archived, so detections keep their origin."""
    rule = get_rule(session, rule_id, lock=True)
    ids = [v.id for v in rule.versions]
    used = session.scalar(select(func.count()).select_from(DetectionEvent).where(DetectionEvent.rule_version_id.in_(ids)))
    if used:
        raise Conflict("rule_in_use", "Detections refer to this rule. Archive it instead.", {"detections": used})
    if rule.status == "enabled":
        raise Conflict("rule_enabled", "Disable the rule before deleting it.")
    session.delete(rule)
    session.commit()


# ---------------------------------------------------------------- tests

def select_flows(capture_ids: list, session_ids: list, time_from=None, time_to=None):
    """Flows of the chosen sources. Without a source: everything except replays, which repeat their capture."""
    F = NetworkFlow
    if capture_ids or session_ids:
        source = or_(F.capture_id.in_(capture_ids) & F.session_id.is_(None), F.session_id.in_(session_ids))
    else:
        source = or_(F.session_id.is_(None), F.session_id.in_(select(MonitoringSession.id).where(MonitoringSession.kind == "live")))
    stmt = select(F).where(source)
    if time_from:
        stmt = stmt.where(F.started_at >= time_from)
    return stmt.where(F.started_at < time_to) if time_to else stmt


def resolve_candidates(session: Session, requested: list[dict]) -> list[dict]:
    """Saved versions or unsaved drafts, optionally with other limits for a window rule's conditions."""
    candidates = []
    for item in requested:
        if item.get("rule_id"):
            version = get_version(session, item["rule_id"], item.get("version"))
            raw, name, version_id = version.definition, f"{version.rule.name} v{version.version}", version.id
        else:
            raw, name, version_id = item["definition"], item.get("name") or "draft", None
        rule = rules.parse(raw)
        variants = item.get("thresholds") or [None]
        for limit in variants:
            variant, label = rule, name
            if limit is not None:
                if rule.kind != "window":
                    raise AppError("thresholds_need_window", "Only window rules have thresholds that can be compared this way.", 422)
                first = rule.conditions[0].model_copy(update={"value": float(limit)})
                variant, label = rule.model_copy(update={"conditions": [first, *rule.conditions[1:]]}), f"{name}, {first.label} {first.op} {limit:g}"
            candidates.append({"label": label[:160], "rule": rules.parse(rules.canonical(variant)), "version_id": version_id,
                               "changed": limit is not None, "threshold": limit})
    labels = [c["label"] for c in candidates]
    if len(set(labels)) != len(labels):
        raise AppError("duplicate_candidates", "The same rule version and threshold was requested twice.", 422)
    return candidates


def load_selection(session: Session, stmt, fields: list[str]) -> pd.DataFrame:
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))
    if total > TEST_FLOW_LIMIT:
        raise AppError("selection_too_large", f"The selection has {total:,} flows; at most {TEST_FLOW_LIMIT:,} can be tested at once. Narrow it down.", 422)
    parts = list(flowframe.load(session, stmt, fields))
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["id", "started_at", "ended_at", "capture_id", "session_id", *flowframe.KEYS, *fields])


def apply(rule, frame: pd.DataFrame) -> dict[str, Any]:
    """Matches of one rule on a frame, with the ids of every flow that takes part."""
    begin = time.perf_counter()
    if frame.empty:
        shown, ids, count, unknown = [], set(), 0, 0
    elif rule.kind == "flow":
        true, undetermined = rules.match_flows(rule, frame)
        matched = frame[true]
        ids, count, unknown = set(map(int, matched["id"])), int(true.sum()), int(undetermined.sum())
        shown = [{"flow_id": int(r["id"]), "started_at": r["started_at"].isoformat(), "matched_values": rules.flow_evidence(rule, r)}
                 for _, r in matched.head(SHOWN_MATCHES).iterrows()]
    else:
        matches, unknown = rules.match_windows(rule, frame)
        ids, count = {i for m in matches for i in m["flow_ids"]}, len(matches)
        shown = [{"group": m["group"], "window_start": pd.Timestamp(m["window_start"], unit="s", tz="UTC").isoformat(), "window_seconds": m["window_seconds"],
                  "context": m["context"], "flows": m["flows"], "measured": m["measured"], "flow_ids": m["flow_ids"][:50]} for m in matches[:SHOWN_MATCHES]]
    return {"flows_evaluated": len(frame), "matches": count, "flows_involved": len(ids), "undetermined": unknown, "examples": shown,
            "examples_shown": len(shown), "seconds": round(time.perf_counter() - begin, 4), "_ids": ids}


def test(session: Session, candidates: list[dict], selection: dict[str, Any]) -> DetectionRun:
    """A dry run over stored flows. It is recorded, but creates neither detections nor alerts."""
    chosen = resolve_candidates(session, candidates)
    fields = list(dict.fromkeys(f for c in chosen for f in rules.fields_used(c["rule"])))
    stmt = select_flows(selection.get("capture_ids") or [], selection.get("session_ids") or [], selection.get("time_from"), selection.get("time_to"))
    frame = load_selection(session, stmt, fields)
    run = DetectionRun(origin="rule_test", creates_alerts=False, configuration={
        "selection": {k: [str(i) for i in v] if isinstance(v, list) else v.isoformat() if v else None for k, v in selection.items()},
        "candidates": [{"label": c["label"], "rule_version_id": str(c["version_id"]) if c["version_id"] else None,
                        "definition": rules.canonical(c["rule"])} for c in chosen]})
    session.add(run)
    session.flush()
    results = {}
    for candidate in chosen:
        result = apply(candidate["rule"], frame)
        results[candidate["label"]] = result.pop("_ids")
        session.add(RuleExecution(run_id=run.id, rule_version_id=candidate["version_id"], flows_evaluated=result["flows_evaluated"],
                                  matches=result["matches"], undetermined=result["undetermined"], seconds=result["seconds"],
                                  result={"candidate": candidate["label"], "modified": candidate["changed"], **result}))
    run.summary = {"flows": len(frame), "comparison": compare(results) if len(results) > 1 else None}
    run.status, run.completed_at = "completed", utcnow()
    session.commit()
    session.refresh(run)
    return run


def compare(results: dict[str, set[int]]) -> list[dict[str, Any]]:
    """Each candidate against the first one, by the flows involved."""
    (base, base_ids), *others = results.items()
    return [{"baseline": base, "candidate": name, "flows_in_both": len(ids & base_ids), "only_baseline": len(base_ids - ids),
             "only_candidate": len(ids - base_ids), "only_baseline_flow_ids": sorted(base_ids - ids)[:100],
             "only_candidate_flow_ids": sorted(ids - base_ids)[:100]} for name, ids in others]


def check_labels(labels: list[dict]) -> None:
    from app.detection.flowframe import FLOW_FIELDS

    for item in labels:
        validate(item["match"], FLOW_FIELDS)
