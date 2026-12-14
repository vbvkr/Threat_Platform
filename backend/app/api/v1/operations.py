"""Validation Lab, historical re-analysis, retention and reports."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import Db, Paging
from app.core import storage
from app.core.errors import Conflict, NotFound
from app.database.listing import paginate
from app.models import HistoricalAnalysis, Report, RetentionRun, StoredFile, ValidationResult, ValidationRun
from app.schemas.api import Page
from app.schemas.soc import (
    PolicyIn,
    PolicyOut,
    ReanalysisIn,
    ReanalysisOut,
    ReanalysisSummary,
    ReportIn,
    ReportOut,
    RetentionPreviewIn,
    RetentionRunIn,
    RetentionRunOut,
    RunStatus,
    ValidationOut,
    ValidationResultOut,
    ValidationSummary,
)
from app.services import cases, jobs, reanalysis, reports, retention, validation

router = APIRouter()
validation_routes = APIRouter(prefix="/validation-runs", tags=["Validation Lab"])
history_routes = APIRouter(prefix="/historical-analyses", tags=["Historical analysis"])
retention_routes = APIRouter(prefix="/retention", tags=["Retention"])
report_routes = APIRouter(prefix="/reports", tags=["Reports"])
MEDIA = {"pdf": "application/pdf", "csv": "text/csv; charset=utf-8"}


# ---------------------------------------------------------------- Validation Lab

@validation_routes.post("", status_code=202, response_model=ValidationOut, summary="Start a validation run")
def start_validation(db: Db, body: validation.ValidationConfig):
    """Offline only: labelled dataset rows, a stored capture or rules on stored flows. Nothing is sent to a network."""
    return validation.start(db, body)


@validation_routes.get("", response_model=Page[ValidationSummary])
def list_validations(db: Db, paging: Paging, kind: Literal["dataset", "replay", "rules"] | None = None, status: RunStatus | None = None,
                     model_version_id: uuid.UUID | None = None):
    V = ValidationRun
    stmt = select(V)
    for column, value in ((V.kind, kind), (V.status, status), (V.model_version_id, model_version_id)):
        if value is not None:
            stmt = stmt.where(column == value)
    return paginate(db, stmt, paging, {"created_at": V.created_at, "name": V.name}, "created_at")


@validation_routes.get("/{run_id}", response_model=ValidationOut)
def read_validation(db: Db, run_id: uuid.UUID):
    return validation.get_run(db, run_id)


@validation_routes.get("/{run_id}/results", response_model=Page[ValidationResultOut], summary="Checked records, mistakes first")
def read_validation_results(
    db: Db, run_id: uuid.UUID, paging: Paging, candidate: Annotated[str | None, Query(max_length=160)] = None,
    outcome: Literal["true_positive", "false_positive", "true_negative", "false_negative", "unlabelled"] | None = None,
):
    """A limited number per outcome is kept. The totals in the run count every record."""
    validation.get_run(db, run_id)
    R = ValidationResult
    stmt = select(R).where(R.run_id == run_id)
    if candidate:
        stmt = stmt.where(R.candidate == candidate)
    if outcome:
        stmt = stmt.where(R.outcome == outcome)
    if paging.sort is None:
        paging.order = "asc"
    return paginate(db, stmt, paging, {"id": R.id, "confidence": R.confidence}, "id")


@validation_routes.delete("/{run_id}", status_code=204)
def delete_validation(db: Db, run_id: uuid.UUID):
    """The replay that a run created stays in the monitoring history."""
    run = validation.get_run(db, run_id)
    if run.status in jobs.ACTIVE:
        raise Conflict("still_running", "Cancel the job of this run first.")
    cases.refuse_if_protected(db, "validation", run_id)
    db.delete(run)
    db.commit()


# ---------------------------------------------------------------- historical re-analysis

@history_routes.post("", status_code=202, response_model=ReanalysisOut, summary="Score a stored source again")
def start_reanalysis(db: Db, body: ReanalysisIn):
    """Adds a new result and compares it with an earlier one. Earlier results never change."""
    return reanalysis.start(db, body.name, body.capture_id, body.dataset_version_id, body.model_version_id, body.baseline_run_id)


@history_routes.get("", response_model=Page[ReanalysisSummary])
def list_reanalyses(db: Db, paging: Paging, capture_id: uuid.UUID | None = None, dataset_version_id: uuid.UUID | None = None):
    H = HistoricalAnalysis
    stmt = select(H)
    if capture_id:
        stmt = stmt.where(H.capture_id == capture_id)
    if dataset_version_id:
        stmt = stmt.where(H.dataset_version_id == dataset_version_id)
    return paginate(db, stmt, paging, {"created_at": H.created_at, "name": H.name}, "created_at")


@history_routes.get("/{analysis_id}", response_model=ReanalysisOut)
def read_reanalysis(db: Db, analysis_id: uuid.UUID):
    return reanalysis.get(db, analysis_id)


@history_routes.get("/{analysis_id}/changes", summary="Records whose prediction changed")
def read_changes(db: Db, analysis_id: uuid.UUID, offset: Annotated[int, Query(ge=0)] = 0,
                 limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict[str, Any]:
    table = reanalysis.changes_table(db, reanalysis.get(db, analysis_id))
    return {"total": table.num_rows, "offset": offset, "limit": limit, "rows": table.slice(offset, limit).to_pylist()}


# ---------------------------------------------------------------- retention

@retention_routes.get("/usage", summary="Measured storage use")
def read_usage(db: Db) -> dict[str, Any]:
    return retention.usage(db)


@retention_routes.get("/policies")
def read_policies(db: Db) -> dict[str, Any]:
    """Every policy is disabled until you enable it, and nothing is removed automatically."""
    return {"policies": [{**PolicyOut.model_validate(p).model_dump(), "description": retention.CATEGORIES[p.category]} for p in retention.policies(db)],
            "never_removed": retention.NEVER_REMOVED}


@retention_routes.put("/policies/{category}", response_model=PolicyOut)
def set_policy(db: Db, category: str, body: PolicyIn):
    return retention.set_policy(db, category, body.enabled, body.keep_days, body.action)


@retention_routes.post("/preview", summary="What would be removed now")
def preview_retention(db: Db, body: RetentionPreviewIn) -> dict[str, Any]:
    """Removes nothing. Returns the confirmation code that a run needs."""
    return {k: v for k, v in retention.preview(db, body.categories).items() if not k.startswith("_")}


@retention_routes.post("/runs", status_code=201, response_model=RetentionRunOut, summary="Remove expired records")
def run_retention(db: Db, body: RetentionRunIn):
    """Cannot be undone. Needs the code of a preview that still describes the same records."""
    return retention.execute(db, body.categories, body.confirmation)


@retention_routes.get("/runs", response_model=Page[RetentionRunOut])
def list_retention_runs(db: Db, paging: Paging):
    return paginate(db, select(RetentionRun), paging, {"created_at": RetentionRun.created_at}, "created_at")


@retention_routes.get("/runs/{run_id}/archive", response_class=FileResponse, summary="Download the archive of a run")
def download_archive(db: Db, run_id: uuid.UUID):
    run = db.get(RetentionRun, run_id)
    if run is None:
        raise NotFound("Retention run", run_id)
    file = db.get(StoredFile, run.archive_file_id) if run.archive_file_id else None
    if file is None:
        raise Conflict("no_archive", "This run archived nothing.")
    return FileResponse(storage.resolve(file.area, file.relative_path), filename=file.original_filename, media_type="application/gzip")


# ---------------------------------------------------------------- reports

@report_routes.get("/types", summary="Available reports and what they need")
def read_report_types() -> list[dict[str, Any]]:
    return [{"kind": k, "description": text, "needs_record_id": needs, "formats": list(MEDIA)} for k, (text, needs, _) in reports.BUILDERS.items()]


@report_routes.post("", status_code=201, response_model=ReportOut, summary="Create a PDF or CSV report")
def create_report(db: Db, body: ReportIn):
    """A report is a snapshot of stored records and is never changed afterwards."""
    return reports.create(db, body.kind, body.format, body.record_id, body.parameters)


@report_routes.get("", response_model=Page[ReportOut])
def list_reports(db: Db, paging: Paging, kind: Annotated[str | None, Query(max_length=32)] = None, format: Literal["pdf", "csv"] | None = None):
    stmt = select(Report)
    if kind:
        stmt = stmt.where(Report.kind == kind)
    if format:
        stmt = stmt.where(Report.format == format)
    return paginate(db, stmt, paging, {"created_at": Report.created_at, "title": Report.title}, "created_at")


@report_routes.get("/{report_id}", response_model=ReportOut)
def read_report(db: Db, report_id: uuid.UUID):
    return reports.get(db, report_id)


@report_routes.get("/{report_id}/download", response_class=FileResponse)
def download_report(db: Db, report_id: uuid.UUID):
    report = reports.get(db, report_id)
    path = storage.resolve(report.file.area, report.file.relative_path)
    return FileResponse(path, filename=report.file.original_filename, media_type=MEDIA[report.format], headers={"X-Content-Type-Options": "nosniff"})


@report_routes.delete("/{report_id}", status_code=204)
def delete_report(db: Db, report_id: uuid.UUID):
    report = reports.get(db, report_id)
    cases.refuse_if_protected(db, "report", report_id)
    file = report.file
    db.delete(report)
    db.flush()
    db.delete(file)
    db.commit()
    storage.remove_file(file.area, file.relative_path)


for part in (validation_routes, history_routes, retention_routes, report_routes):
    router.include_router(part)
