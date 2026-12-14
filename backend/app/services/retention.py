"""Retention: what may expire, what is protected, and removal only after an explicit confirmation.

Nothing is ever removed on a timer. Policies are disabled until the user enables them, and a run needs the
confirmation code of a preview that still describes exactly the same records.
Datasets, splits, models, validation runs, investigations and incidents are not retention categories.
"""

import gzip
import hashlib
import json
import logging
import os
import shutil
import stat
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.inspection import inspect
from sqlalchemy.orm import Session

from app.core import storage
from app.core.errors import AppError, Conflict
from app.database.base import utcnow
from app.models import (
    Alert,
    AlertGroup,
    AnomalyResult,
    Capture,
    DetectionEvent,
    HistoricalAnalysis,
    Host,
    InferenceRun,
    Job,
    MonitoringSession,
    NetworkFlow,
    Prediction,
    Report,
    RetentionPolicy,
    RetentionRun,
    SearchExecution,
    StoredFile,
    ValidationRun,
)
from app.services.activity import record
from app.services.alerts import FINAL
from app.services.cases import protected

logger = logging.getLogger(__name__)
CATEGORIES = {
    "captures": "Packet captures with their flows, predictions, detections, alerts, replays, validations and re-analyses",
    "live_sessions": "Ended live sessions with their flows, predictions, detections and alerts",
    "replays": "Ended replays with their flows, predictions and detections",
    "dataset_predictions": "Predictions on files, batches and single records, with their result files. The files themselves are kept",
    "decided_alerts": "Alerts that were resolved or marked as false positives, with their detections. The flows are kept",
    "reports": "Generated report files",
    "search_history": "Executed hunting queries. Saved searches are kept",
}
NEVER_REMOVED = [
    "Anything that an open investigation or incident uses, including the capture or session it comes from",
    "Model artifacts, splits and datasets, because stored results could not be reproduced without them",
    "Investigations and incidents",
    "Captures and sessions with unfinished jobs",
    "Predictions that a re-analysis was compared with",
]
DEFAULT_DAYS, MAX_PER_RUN = 90, 5000


def policies(session: Session) -> list[RetentionPolicy]:
    """Every category. Those never configured are shown with their defaults and are disabled."""
    known = {p.category: p for p in session.scalars(select(RetentionPolicy))}
    default = {"enabled": False, "keep_days": DEFAULT_DAYS, "action": "archive"}
    return [known.get(c) or RetentionPolicy(category=c, updated_at=utcnow(), **default) for c in CATEGORIES]


def set_policy(session: Session, category: str, enabled: bool, keep_days: int, action: str) -> RetentionPolicy:
    if category not in CATEGORIES:
        raise AppError("unknown_category", f"Choose one of {list(CATEGORIES)}.", 422)
    policy = session.get(RetentionPolicy, category) or RetentionPolicy(category=category)
    policy.enabled, policy.keep_days, policy.action = enabled, keep_days, action
    session.add(policy)
    record(session, "retention", "policy_changed", f"Retention of {category}: {'on' if enabled else 'off'}, {keep_days} days, {action}")
    session.commit()
    return policy


def usage(session: Session) -> dict[str, Any]:
    """Measured sizes of the storage areas and the database."""
    areas = {}
    for area in storage.AREAS:
        sizes = [p.stat().st_size for p in storage.area_root(area).rglob("*") if p.is_file()]
        areas[area] = {"files": len(sizes), "bytes": sum(sizes)}
    tables = session.execute(text(
        "SELECT relname, pg_total_relation_size(relid) FROM pg_catalog.pg_statio_user_tables ORDER BY 2 DESC LIMIT 15")).all()
    disk = shutil.disk_usage(storage.area_root("tmp"))
    return {"areas": areas, "database_bytes": session.scalar(select(func.pg_database_size(func.current_database()))),
            "largest_tables": [{"table": n, "bytes": int(b)} for n, b in tables], "disk_free_bytes": disk.free, "disk_total_bytes": disk.total}


def _expired(session: Session, policy: RetentionPolicy, now: datetime, guard: dict[str, set], busy: set[str]) -> tuple[list[Any], int]:
    """(ids that may be removed, number of expired records that are kept because they are protected)"""
    limit = now - timedelta(days=policy.keep_days)
    S, R = MonitoringSession, InferenceRun
    if policy.category == "captures":
        ids = session.scalars(select(Capture.id).where(Capture.created_at < limit, Capture.status.in_(("ready", "failed")))).all()
        # Replays go with their capture, so a protected replay protects the capture as well.
        keep = set(guard["capture"]) | set(session.scalars(select(S.capture_id).where(S.id.in_(guard["session"]), S.capture_id.is_not(None))))
        keep |= {i for i in ids if str(i) in busy}
    elif policy.category in ("live_sessions", "replays"):
        kind = "live" if policy.category == "live_sessions" else "replay"
        ids = session.scalars(select(S.id).where(S.kind == kind, S.ended_at < limit, S.status.not_in(("pending", "running")))).all()
        keep = set(guard["session"]) | {i for i in ids if str(i) in busy}
    elif policy.category == "dataset_predictions":
        ids = session.scalars(select(R.id).where(
            R.source.in_(("single", "batch", "dataset")), R.created_at < limit, R.status.not_in(("pending", "running")))).all()
        keep = set(session.scalars(select(HistoricalAnalysis.baseline_run_id)))
        if guard["dataset"] or guard["explanation"]:
            from app.models import Explanation

            explained = select(Prediction.run_id).join(Explanation, Explanation.prediction_id == Prediction.id)
            keep |= set(session.scalars(explained.where(Explanation.id.in_(guard["explanation"]))))
            keep |= set(session.scalars(select(R.id).where(R.dataset_version_id.in_(guard["dataset"]))))
    elif policy.category == "decided_alerts":
        ids = session.scalars(select(Alert.id).where(Alert.status.in_(FINAL), Alert.updated_at < limit)).all()
        keep = set(guard["alert"])
    elif policy.category == "reports":
        ids, keep = session.scalars(select(Report.id).where(Report.created_at < limit)).all(), set(guard["report"])
    else:
        ids, keep = session.scalars(select(SearchExecution.id).where(SearchExecution.created_at < limit)).all(), set()
    allowed = sorted((i for i in ids if i not in keep), key=str)
    return allowed[:MAX_PER_RUN], len(ids) - len(allowed)


def preview(session: Session, categories: list[str] | None = None, now: datetime | None = None) -> dict[str, Any]:
    """What a run would remove now. The confirmation code covers every single record."""
    if unknown := set(categories or []) - set(CATEGORIES):
        raise AppError("unknown_category", f"Unknown categories: {sorted(unknown)}.", 422, {"allowed": list(CATEGORIES)})
    now, guard = now or utcnow(), protected(session)
    active = session.scalars(select(Job).where(Job.status.in_(("pending", "running"))))
    busy = {str(v) for job in active for v in job.payload.values()}
    entries, chosen = [], {}
    for policy in policies(session):
        if categories and policy.category not in categories:
            continue
        ids, kept = _expired(session, policy, now, guard, busy) if policy.enabled else ([], 0)
        chosen[policy.category] = ids
        entries.append({"category": policy.category, "enabled": policy.enabled, "keep_days": policy.keep_days, "action": policy.action,
                        "expired": len(ids), "protected": kept, "examples": [str(i) for i in ids[:20]]})
    content = [[e["category"], e["action"], [str(i) for i in chosen[e["category"]]]] for e in entries if e["expired"]]
    return {"generated_at": now, "categories": entries, "total": sum(e["expired"] for e in entries), "never_removed": NEVER_REMOVED,
            "confirmation": hashlib.sha256(json.dumps(content).encode()).hexdigest()[:16] if content else None, "_ids": chosen}


def execute(session: Session, categories: list[str] | None, confirmation: str) -> RetentionRun:
    # No case can link or cite a record between this check and the removal.
    session.execute(text("LOCK TABLE case_links, case_evidence IN SHARE ROW EXCLUSIVE MODE"))
    plan = preview(session, categories)
    ids = plan.pop("_ids")
    if plan["confirmation"] is None:
        raise Conflict("nothing_expired", "There is nothing to remove.")
    if confirmation != plan["confirmation"]:
        raise Conflict("confirmation_mismatch", "The records changed since the preview. Check a new preview and confirm it.")
    run = RetentionRun(id=uuid.uuid4(), result={}, policies=[
        {k: e[k] for k in ("category", "keep_days", "action")} for e in plan["categories"] if e["enabled"]])
    archived = [e["category"] for e in plan["categories"] if e["action"] == "archive" and ids[e["category"]]]
    archive_path, records = None, 0
    folders: list[tuple[str, str]] = []
    files: list[tuple[str, str]] = []
    try:
        if archived:
            archive_path = storage.area_root("archive") / f"retention-{run.id}.jsonl.gz"
            archive_path.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(archive_path, "wt", encoding="utf-8") as handle:
                records = sum(_archive(session, category, ids[category], handle) for category in archived)
            os.chmod(archive_path, stat.S_IREAD)
            file = StoredFile(area="archive", relative_path=archive_path.name, original_filename=archive_path.name, format="jsonl.gz",
                              size_bytes=archive_path.stat().st_size, sha256=storage.sha256_file(archive_path))
            session.add(file)
            session.flush()
            run.archive_file_id = file.id
        for entry in plan["categories"]:
            _remove(session, entry["category"], ids[entry["category"]], folders, files)
        run.result = {
            "removed": {c: len(i) for c, i in ids.items() if i}, "archived_categories": archived, "archived_records": records,
            "protected": {e["category"]: e["protected"] for e in plan["categories"] if e["protected"]}}
        session.add(run)
        record(session, "retention", "executed", f"Retention removed {plan['total']} records", details=run.result)
        session.commit()
    except BaseException:
        session.rollback()
        if archive_path is not None and archive_path.exists():
            os.chmod(archive_path, stat.S_IWRITE)
            archive_path.unlink()
        raise
    # Files go last: a failure here leaves an unused file, never a record without its file.
    for area, relative in files:
        storage.remove_file(area, relative)
    for area, folder in folders:
        try:
            storage.remove_tree(area, folder)
        except OSError:
            logger.exception("Could not remove %s/%s", area, folder)
    return run


def _rows(session: Session, model, condition, handle) -> int:
    count, names = 0, [c.key for c in inspect(model).column_attrs]
    columns = [getattr(model, n) for n in names]
    for row in session.execute(select(*columns).where(condition).execution_options(yield_per=500)):
        handle.write(json.dumps({"table": model.__tablename__, **dict(zip(names, row))}, default=str) + "\n")
        count += 1
    return count


def _archive(session: Session, category: str, ids: list, handle) -> int:
    """One JSON line per record. Packet files are not archived; their name, size and hash are."""
    R, D, F = InferenceRun, DetectionEvent, NetworkFlow
    if category == "reports":
        return _rows(session, Report, Report.id.in_(ids), handle)
    if category == "search_history":
        return _rows(session, SearchExecution, SearchExecution.id.in_(ids), handle)
    if category == "decided_alerts":
        detections = select(Alert.detection_id).where(Alert.id.in_(ids))
        return _rows(session, D, D.id.in_(detections), handle) + _rows(session, Alert, Alert.id.in_(ids), handle)
    if category == "dataset_predictions":
        parts = [(R, R.id.in_(ids)), (Prediction, Prediction.run_id.in_(ids)), (AnomalyResult, AnomalyResult.run_id.in_(ids))]
        return sum(_rows(session, model, condition, handle) for model, condition in parts)
    sessions = select(MonitoringSession.id).where(MonitoringSession.capture_id.in_(ids))
    if category == "captures":
        parts = [(StoredFile, StoredFile.id.in_(select(Capture.file_id).where(Capture.id.in_(ids)))), (Capture, Capture.id.in_(ids)),
                 (MonitoringSession, MonitoringSession.id.in_(sessions)), (ValidationRun, ValidationRun.capture_id.in_(ids)),
                 (HistoricalAnalysis, HistoricalAnalysis.capture_id.in_(ids))]
        belongs = lambda model: or_(model.capture_id.in_(ids), model.session_id.in_(sessions))  # noqa: E731
    else:
        parts = [(MonitoringSession, MonitoringSession.id.in_(ids))]
        belongs = lambda model: model.session_id.in_(ids)  # noqa: E731
    runs, detections = select(R.id).where(belongs(R)), select(D.id).where(belongs(D))
    parts += [(F, belongs(F)), (Host, belongs(Host)), (R, belongs(R)), (Prediction, Prediction.run_id.in_(runs)),
              (AnomalyResult, AnomalyResult.run_id.in_(runs)), (D, belongs(D)), (Alert, Alert.detection_id.in_(detections))]
    return sum(_rows(session, model, condition, handle) for model, condition in parts)


def _remove(session: Session, category: str, ids: list, folders: list, files: list) -> None:
    if not ids:
        return

    def delete(model, condition) -> None:
        session.query(model).filter(condition).delete(synchronize_session=False)

    def stored(model, column) -> list[StoredFile]:
        return list(session.scalars(select(StoredFile).join(model, column == StoredFile.id).where(model.id.in_(ids))))

    if category == "captures":
        found = stored(Capture, Capture.file_id)
        comparisons = session.scalars(select(StoredFile).join(HistoricalAnalysis, HistoricalAnalysis.changes_file_id == StoredFile.id).where(
            HistoricalAnalysis.capture_id.in_(ids))).all()
        folders += [(f.area, f.relative_path.split("/")[0]) for f in found]
        files += [(f.area, f.relative_path) for f in comparisons]
        delete(Capture, Capture.id.in_(ids))
        delete(StoredFile, StoredFile.id.in_([f.id for f in (*found, *comparisons)]))
    elif category in ("live_sessions", "replays"):
        delete(MonitoringSession, MonitoringSession.id.in_(ids))
    elif category == "dataset_predictions":
        found = stored(InferenceRun, InferenceRun.output_file_id)
        files += [(f.area, f.relative_path) for f in found]
        delete(InferenceRun, InferenceRun.id.in_(ids))
        delete(StoredFile, StoredFile.id.in_([f.id for f in found]))
    elif category == "decided_alerts":
        pairs = session.execute(select(Alert.detection_id, Alert.group_id).where(Alert.id.in_(ids))).all()
        delete(DetectionEvent, DetectionEvent.id.in_([p.detection_id for p in pairs]))
        for group_id in {p.group_id for p in pairs}:  # Counts and times must describe the alerts that remain.
            count, first, last = session.execute(select(func.count(), func.min(Alert.occurred_at), func.max(Alert.occurred_at)).where(
                Alert.group_id == group_id)).one()
            if count:
                group = session.get(AlertGroup, group_id)
                group.alert_count, group.first_occurrence, group.last_occurrence = count, first, last
            else:
                delete(AlertGroup, AlertGroup.id == group_id)
    elif category == "reports":
        found = stored(Report, Report.file_id)
        files += [(f.area, f.relative_path) for f in found]
        delete(Report, Report.id.in_(ids))
        delete(StoredFile, StoredFile.id.in_([f.id for f in found]))
    else:
        delete(SearchExecution, SearchExecution.id.in_(ids))
