"""Job records: creation, cancellation and final state changes."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.database.base import utcnow
from app.models import (
    Capture,
    Dataset,
    DatasetVersion,
    DetectionRun,
    HistoricalAnalysis,
    InferenceRun,
    Job,
    MonitoringSession,
    ValidationRun,
)

ACTIVE = ("pending", "running")


def enqueue(session: Session, job_type: str, payload: dict[str, Any], dataset_id: uuid.UUID | None = None) -> Job:
    """Add a job to the caller's transaction. It becomes visible to workers on commit."""
    job = Job(type=job_type, payload=payload, dataset_id=dataset_id)
    session.add(job)
    session.flush()
    return job


def get_job(session: Session, job_id: uuid.UUID, lock: bool = False) -> Job:
    job = session.get(Job, job_id, with_for_update=lock or None, populate_existing=lock)
    if job is None:
        raise NotFound("Job", job_id)
    return job


def active_jobs(session: Session, dataset_id: uuid.UUID) -> list[Job]:
    return list(session.scalars(select(Job).where(Job.dataset_id == dataset_id, Job.status.in_(ACTIVE))))


def finish(
    session: Session,
    job: Job,
    status: str,
    result: dict[str, Any] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    """Move a job to its final state and keep the dataset version's status consistent."""
    job.status, job.result = status, result
    job.error_code, job.error_message = error_code, error_message
    job.completed_at, job.pid, job.run_token = utcnow(), None, None
    if status != "completed":
        _close_owner(session, job, status, error_message)
    version_id = job.payload.get("dataset_version_id")
    if status == "completed" or job.type != "dataset_profile" or not version_id:
        return
    version = session.get(DatasetVersion, uuid.UUID(version_id))
    # A failed re-run leaves an already profiled version usable.
    if version and version.status != "ready":
        version.status = "failed" if status == "failed" else "pending"
        version.status_message = error_message or "Processing was cancelled. Run the profile again."


def _close_owner(session: Session, job: Job, status: str, message: str | None) -> None:
    """Records with their own status must not stay "running" when their job ends early."""
    now = utcnow()
    unfinished = select(InferenceRun).where(InferenceRun.job_id == job.id, InferenceRun.status.in_(ACTIVE))
    for run in session.scalars(unfinished):
        run.status, run.error_message, run.completed_at = status, message, now
    for model in (ValidationRun, HistoricalAnalysis):
        for owner in session.scalars(select(model).where(model.job_id == job.id, model.status.in_(ACTIVE))):
            owner.status, owner.error_message, owner.completed_at = status, message, now
    replays = list(session.scalars(select(MonitoringSession).where(MonitoringSession.job_id == job.id)))
    if job.type in ("capture_analyse", "capture_replay", "detection_run", "validation_run"):
        # Live sessions also have running checks, but they belong to the server and not to a job.
        checks = select(DetectionRun).where(DetectionRun.status == "running")
        if replays:
            checks = checks.where(DetectionRun.session_id.in_([r.id for r in replays]))
        elif session_id := job.payload.get("session_id"):
            checks = checks.where(DetectionRun.session_id == uuid.UUID(session_id))
        else:
            capture_id = job.payload.get("capture_id")
            checks = checks.where(DetectionRun.capture_id == (uuid.UUID(capture_id) if capture_id else None), DetectionRun.session_id.is_(None))
        for run in session.scalars(checks):
            run.status, run.error_message, run.completed_at = status, message, now
    if job.type == "capture_analyse":
        capture = session.get(Capture, uuid.UUID(job.payload["capture_id"]))
        if capture:
            capture.status, capture.status_message = "failed", message
    for replay in replays:
        if replay.status in ACTIVE:
            replay.status = "stopped" if status == "cancelled" else "failed"
            replay.error_message, replay.ended_at = message, now


def request_cancel(session: Session, job_id: uuid.UUID) -> Job:
    job = get_job(session, job_id, lock=True)
    if job.status not in ACTIVE:
        raise Conflict("job_finished", f"The job is already {job.status}.")
    job.cancel_requested = True
    if job.status == "pending":
        finish(session, job, "cancelled", error_code="cancelled", error_message="Cancelled before it started.")
    session.commit()
    return job


def enqueue_profile(session: Session, dataset: Dataset, version: DatasetVersion) -> Job:
    return enqueue(session, "dataset_profile", {"dataset_version_id": str(version.id)}, dataset.id)
