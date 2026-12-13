"""Background job endpoints."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import Db, Paging
from app.database.listing import paginate
from app.models import Job
from app.schemas.api import JobOut, Page
from app.services import jobs

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.get("", response_model=Page[JobOut])
def list_jobs(
    db: Db,
    paging: Paging,
    status: Literal["pending", "running", "completed", "failed", "cancelled"] | None = None,
    type: Annotated[str | None, Query(max_length=50)] = None,
    dataset_id: uuid.UUID | None = None,
):
    stmt = select(Job)
    if status:
        stmt = stmt.where(Job.status == status)
    if type:
        stmt = stmt.where(Job.type == type)
    if dataset_id:
        stmt = stmt.where(Job.dataset_id == dataset_id)
    sortable = {"created_at": Job.created_at, "started_at": Job.started_at, "completed_at": Job.completed_at}
    return paginate(db, stmt, paging, sortable, "created_at")


@router.get("/{job_id}", response_model=JobOut)
def read_job(db: Db, job_id: uuid.UUID):
    return jobs.get_job(db, job_id)


@router.post("/{job_id}/cancel", response_model=JobOut)
def cancel_job(db: Db, job_id: uuid.UUID):
    """Pending jobs stop at once. Running jobs stop at their next checkpoint, or are ended after ten seconds."""
    return jobs.request_cancel(db, job_id)
