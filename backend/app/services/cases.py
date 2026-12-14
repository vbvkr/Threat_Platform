"""Investigations and incidents. Both are cases; incidents add containment, an owner and linked investigations."""

import os
import stat
import uuid
from typing import Any, BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.models import (
    Capture,
    Case,
    CaseEvidence,
    CaseFinding,
    CaseLink,
    CaseNote,
    DatasetVersion,
    Explanation,
    HistoricalAnalysis,
    Host,
    NetworkFlow,
    Report,
    StoredFile,
    ValidationRun,
)
from app.services import alerts
from app.services.activity import record

OPEN = ("open", "in_progress", "contained")
TRANSITIONS = {
    "investigation": {"open": {"in_progress", "resolved"}, "in_progress": {"open", "resolved"},
                      "resolved": {"in_progress", "closed"}, "closed": {"in_progress"}},
    "incident": {"open": {"in_progress", "contained", "resolved"}, "in_progress": {"contained", "resolved"},
                 "contained": {"in_progress", "resolved"}, "resolved": {"in_progress", "closed"}, "closed": {"in_progress"}},
}
REFERENCES = {
    "capture": Capture, "dataset": DatasetVersion, "validation": ValidationRun, "reanalysis": HistoricalAnalysis,
    "report": Report, "explanation": Explanation,
}


def get_case(session: Session, kind: str, case_id: uuid.UUID, lock: bool = False) -> Case:
    case = session.get(Case, case_id, with_for_update=lock or None, populate_existing=lock)
    if case is None or case.kind != kind:
        raise NotFound(kind.capitalize(), case_id)
    return case


def _editable(session: Session, kind: str, case_id: uuid.UUID) -> Case:
    case = get_case(session, kind, case_id, lock=True)
    if case.status == "closed":
        raise Conflict("case_closed", f"This {kind} is closed. Reopen it before changing it.")
    return case


def _log(session: Session, case: Case, action: str, text: str, **details) -> None:
    case.updated_at = utcnow()
    record(session, case.kind, action, f"{case.reference}: {text}", severity=case.severity, case_id=case.id, details=details)


def create(session: Session, kind: str, values: dict[str, Any], alert_ids=(), investigation_ids=()) -> Case:
    case = Case(kind=kind, **values)
    session.add(case)
    session.flush()
    _log(session, case, "created", f"created - {case.title}")
    for alert_id in dict.fromkeys(alert_ids):
        _link(session, case, "alert", alert_id)
    for investigation_id in dict.fromkeys(investigation_ids):
        _link(session, case, "investigation", investigation_id)
    session.commit()
    return case


def edit(session: Session, kind: str, case_id: uuid.UUID, changes: dict[str, Any]) -> Case:
    case = _editable(session, kind, case_id)
    changed = {k: {"from": getattr(case, k), "to": v} for k, v in changes.items() if getattr(case, k) != v}
    for key, value in changes.items():
        setattr(case, key, value)
    if changed:
        _log(session, case, "updated", "updated " + ", ".join(changed), changes=changed)
    session.commit()
    return case


def set_status(session: Session, kind: str, case_id: uuid.UUID, status: str, resolution: str | None) -> Case:
    case = get_case(session, kind, case_id, lock=True)
    allowed = TRANSITIONS[kind][case.status]
    if status not in allowed:
        raise Conflict("invalid_transition", f"This {kind} is {case.status} and cannot become {status}.", {"allowed": sorted(allowed)})
    previous = case.status
    if status == "resolved":
        if not resolution:
            raise AppError("resolution_required", f"Describe how the {kind} was resolved.", 422)
        case.resolution, case.resolved_at = resolution, utcnow()
    elif status != "closed":
        case.resolved_at = None
        if previous in ("resolved", "closed"):
            case.resolution = None  # The earlier text stays in the history below.
    case.status = status
    reopened = previous in ("resolved", "closed") and status == "in_progress"
    _log(session, case, "reopened" if reopened else status, "reopened" if reopened else status.replace("_", " "),
         **{"from": previous, "to": status, "resolution": resolution})
    session.commit()
    return case


def add_note(session: Session, kind: str, case_id: uuid.UUID, text: str) -> CaseNote:
    case = _editable(session, kind, case_id)
    note = CaseNote(case_id=case.id, text=text)
    session.add(note)
    session.flush()
    _log(session, case, "note_added", "note added", note_id=note.id)
    session.commit()
    return note


def add_finding(session: Session, kind: str, case_id: uuid.UUID, values: dict[str, Any]) -> CaseFinding:
    case = _editable(session, kind, case_id)
    finding = CaseFinding(case_id=case.id, **values)
    session.add(finding)
    session.flush()
    _log(session, case, "finding_added", f"finding - {finding.title}", finding_id=finding.id, verdict=finding.verdict)
    session.commit()
    return finding


# ---------------------------------------------------------------- links

def _snapshot(session: Session, case: Case, kind: str, target: Any) -> tuple[str, dict[str, Any]]:
    """(column, the facts to keep when the record is deleted later)"""
    if kind == "alert":
        alert = alerts.get_alert(session, target, lock=True)
        alerts.start_investigating(session, alert, case.id)
        d = alert.detection
        return "alert_id", {"id": str(alert.id), "title": alert.title, "severity": alert.severity, "occurred_at": alert.occurred_at.isoformat(),
                            "source": d.source, "src_ip": d.src_ip, "dst_ip": d.dst_ip}
    if kind == "flow":
        flow = session.get(NetworkFlow, target)
        if flow is None:
            raise NotFound("Flow", target)
        return "flow_id", {"id": flow.id, "src_ip": flow.src_ip, "dst_ip": flow.dst_ip, "src_port": flow.src_port, "dst_port": flow.dst_port,
                           "protocol": flow.protocol, "started_at": flow.started_at.isoformat(), "wire_bytes": flow.wire_bytes,
                           "capture_id": flow.capture_id and str(flow.capture_id), "session_id": flow.session_id and str(flow.session_id)}
    if kind == "host":
        host = session.get(Host, target)
        if host is None:
            raise NotFound("Host", target)
        return "host_id", {"id": host.id, "ip": host.ip, "capture_id": host.capture_id and str(host.capture_id), "session_id": host.session_id and str(host.session_id)}
    if case.kind != "incident":
        raise AppError("incident_only", "Only incidents can link investigations.", 422)
    other = get_case(session, "investigation", target)
    return "investigation_id", {"id": str(other.id), "reference": other.reference, "title": other.title}


def _link(session: Session, case: Case, kind: str, target: Any) -> CaseLink:
    column, snapshot = _snapshot(session, case, kind, target)
    existing = session.scalar(select(CaseLink).where(CaseLink.case_id == case.id, getattr(CaseLink, column) == target))
    if existing:
        return existing
    link = CaseLink(case_id=case.id, kind=kind, snapshot=snapshot, **{column: target})
    session.add(link)
    session.flush()
    _log(session, case, "linked", f"{kind} linked - {snapshot.get('title') or snapshot.get('ip') or snapshot['id']}", kind=kind, target=snapshot["id"])
    return link


def link(session: Session, kind: str, case_id: uuid.UUID, target_kind: str, target: Any) -> CaseLink:
    case = _editable(session, kind, case_id)
    result = _link(session, case, target_kind, target)
    session.commit()
    return result


def unlink(session: Session, kind: str, case_id: uuid.UUID, link_id: int) -> None:
    case = _editable(session, kind, case_id)
    found = session.get(CaseLink, link_id)
    if found is None or found.case_id != case.id:
        raise NotFound("Link", link_id)
    _log(session, case, "unlinked", f"{found.kind} unlinked", kind=found.kind, snapshot=found.snapshot)
    session.delete(found)
    session.commit()


# ---------------------------------------------------------------- evidence

def add_file(session: Session, kind: str, case_id: uuid.UUID, stream: BinaryIO, filename: str | None, title: str | None, description: str) -> CaseEvidence:
    """Store a file unchanged and read-only. It is never opened, parsed or executed."""
    case = _editable(session, kind, case_id)
    name = storage.sanitise_filename(filename, "evidence")
    temporary, size, sha256 = storage.receive_stream(stream, get_settings().max_capture_mb * 1024 * 1024)
    final = None
    try:
        if size == 0:
            raise AppError("empty_file", "The file is empty.", 422)
        relative = f"{uuid.uuid4().hex}/{name}"
        final = storage.resolve("evidence", relative)
        final.parent.mkdir(parents=True)
        os.replace(temporary, final)
        os.chmod(final, stat.S_IREAD)
        file = StoredFile(area="evidence", relative_path=relative, original_filename=name, format="evidence", size_bytes=size, sha256=sha256)
        evidence = CaseEvidence(case_id=case.id, kind="file", title=title or name, description=description, file=file, sha256=sha256)
        session.add(evidence)
        session.flush()
        _log(session, case, "evidence_added", f"evidence - {evidence.title}", evidence_id=str(evidence.id), sha256=sha256)
        session.commit()
    except BaseException:
        session.rollback()
        temporary.unlink(missing_ok=True)
        if final is not None and final.exists():
            os.chmod(final, stat.S_IWRITE)
            storage.remove_tree("evidence", final.parent.name)
        raise
    return evidence


def add_reference(session: Session, kind: str, case_id: uuid.UUID, target_kind: str, target: uuid.UUID, title: str | None, description: str) -> CaseEvidence:
    """Refer to a stored record. Files keep the hash that they have now."""
    case = _editable(session, kind, case_id)
    record_ = session.get(REFERENCES[target_kind], target)
    if record_ is None:
        raise NotFound(target_kind.capitalize(), target)
    file = getattr(record_, "file", None)
    default = getattr(record_, "name", None) or getattr(record_, "title", None) or f"{target_kind} {target}"
    evidence = CaseEvidence(case_id=case.id, kind=target_kind, title=(title or default)[:200], description=description, reference_id=target,
                            sha256=file.sha256 if file else getattr(record_, "source_sha256", None))
    session.add(evidence)
    session.flush()
    _log(session, case, "evidence_added", f"evidence - {evidence.title}", evidence_id=str(evidence.id), sha256=evidence.sha256)
    session.commit()
    return evidence


def get_evidence(session: Session, kind: str, case_id: uuid.UUID, evidence_id: uuid.UUID) -> CaseEvidence:
    get_case(session, kind, case_id)
    evidence = session.get(CaseEvidence, evidence_id)
    if evidence is None or evidence.case_id != case_id:
        raise NotFound("Evidence", evidence_id)
    return evidence


def verify_evidence(session: Session, evidence: CaseEvidence) -> dict[str, Any]:
    """Hash the stored file again and compare it with the hash taken when it was added."""
    file = evidence.file
    if file is None and evidence.reference_id:
        file = getattr(session.get(REFERENCES[evidence.kind], evidence.reference_id), "file", None)
    if file is None:
        return {"evidence_id": evidence.id, "checked": False, "intact": None, "reason": "This evidence has no file, or its record was deleted."}
    path = storage.resolve(file.area, file.relative_path)
    if not path.is_file():
        return {"evidence_id": evidence.id, "checked": True, "intact": False, "reason": "The file is missing."}
    current = storage.sha256_file(path)
    intact = current == evidence.sha256
    return {"evidence_id": evidence.id, "checked": True, "intact": intact, "sha256": current, "recorded_sha256": evidence.sha256,
            "reason": None if intact else "The file changed after it was added."}


# ---------------------------------------------------------------- protection

def protected(session: Session) -> dict[str, set]:
    """Records that open investigations and incidents rely on, including the sources of linked records."""
    from app.models import Alert, DetectionEvent

    open_cases = select(Case.id).where(Case.status.in_(OPEN))
    links = session.scalars(select(CaseLink).where(CaseLink.case_id.in_(open_cases))).all()
    result: dict[str, set] = {k: set() for k in ("alert", "flow", "host", "capture", "session", "dataset", "validation", "reanalysis", "report", "explanation")}
    for item in links:
        for key in ("alert", "flow", "host"):
            if value := getattr(item, f"{key}_id"):
                result[key].add(value)

    def add_source(capture_id, session_id) -> None:
        # A replay belongs to its capture, and deleting the capture would delete the replay too.
        if capture_id:
            result["capture"].add(capture_id)
        if session_id:
            result["session"].add(session_id)

    for model, key, column in ((NetworkFlow, "flow", NetworkFlow.id), (Host, "host", Host.id)):
        for capture_id, session_id in session.execute(select(model.capture_id, model.session_id).where(column.in_(result[key]))):
            add_source(capture_id, session_id)
    for capture_id, session_id in session.execute(
            select(DetectionEvent.capture_id, DetectionEvent.session_id).join(Alert, Alert.detection_id == DetectionEvent.id).where(Alert.id.in_(result["alert"]))):
        add_source(capture_id, session_id)
    for kind, reference in session.execute(select(CaseEvidence.kind, CaseEvidence.reference_id).where(
            CaseEvidence.case_id.in_(open_cases), CaseEvidence.reference_id.is_not(None))):
        result[kind].add(reference)
    for capture_id, session_id in session.execute(select(ValidationRun.capture_id, ValidationRun.session_id).where(ValidationRun.id.in_(result["validation"]))):
        add_source(capture_id, session_id)
    for capture_id, version_id in session.execute(
            select(HistoricalAnalysis.capture_id, HistoricalAnalysis.dataset_version_id).where(HistoricalAnalysis.id.in_(result["reanalysis"]))):
        add_source(capture_id, None)
        if version_id:
            result["dataset"].add(version_id)
    return result


def refuse_if_protected(session: Session, kind: str, record_id: Any) -> None:
    if record_id in protected(session)[kind]:
        raise Conflict("evidence_in_use", "An open investigation or incident uses this record. Resolve it or remove the link first.")
