"""Investigations and incidents. Both offer the same operations below their own path."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import or_, select

from app.api.deps import Db, Paging, like
from app.core import storage
from app.core.errors import AppError, Conflict
from app.database.listing import paginate
from app.models import ActivityEvent, Case, CaseEvidence, CaseFinding, CaseLink, CaseNote
from app.schemas.api import Page
from app.schemas.soc import (
    ActivityOut,
    CaseDetail,
    CaseEdit,
    CaseOut,
    CaseStatus,
    CaseStatusIn,
    EvidenceOut,
    EvidenceReferenceIn,
    FindingIn,
    FindingOut,
    IncidentIn,
    InvestigationIn,
    LinkIn,
    LinkOut,
    NoteIn,
    NoteOut,
    Severity,
)
from app.services import cases
from app.services.alerts import severity_order

router = APIRouter()


def _detail(db, case: Case) -> dict[str, Any]:
    def of(model):
        return db.scalars(select(model).where(model.case_id == case.id).order_by(model.created_at, model.id)).all()

    parents = select(CaseLink.case_id).where(CaseLink.investigation_id == case.id)
    return {**CaseOut.model_validate(case).model_dump(), "allowed_statuses": sorted(cases.TRANSITIONS[case.kind][case.status]),
            "notes": of(CaseNote), "findings": of(CaseFinding), "links": of(CaseLink), "evidence": of(CaseEvidence),
            "incidents": db.scalars(select(Case).where(Case.id.in_(parents)).order_by(Case.number)).all()}


def _routes(kind: str, body_type: type) -> APIRouter:
    part = APIRouter(prefix=f"/{kind}s", tags=[f"{kind.capitalize()}s"])

    @part.get("", response_model=Page[CaseOut], name=f"list_{kind}s")
    def list_cases(db: Db, paging: Paging, status: CaseStatus | None = None, severity: Severity | None = None,
                   owner: Annotated[str | None, Query(max_length=120)] = None, search: Annotated[str | None, Query(max_length=200)] = None):
        stmt = select(Case).where(Case.kind == kind)
        for column, value in ((Case.status, status), (Case.severity, severity), (Case.owner, owner)):
            if value is not None:
                stmt = stmt.where(column == value)
        if search:
            stmt = stmt.where(or_(Case.title.ilike(like(search), escape="\\"), Case.description.ilike(like(search), escape="\\")))
        sortable = {"updated_at": Case.updated_at, "created_at": Case.created_at, "severity": severity_order(Case.severity), "title": Case.title}
        return paginate(db, stmt, paging, sortable, "updated_at")

    @part.post("", status_code=201, response_model=CaseDetail, name=f"create_{kind}")
    def create_case(db: Db, body: body_type):
        """Linked alerts move to "investigating" unless they were already decided."""
        values = body.model_dump()
        alert_ids, investigation_ids = values.pop("alert_ids"), values.pop("investigation_ids", [])
        return _detail(db, cases.create(db, kind, values, alert_ids, investigation_ids))

    @part.get("/{case_id}", response_model=CaseDetail, name=f"read_{kind}")
    def read_case(db: Db, case_id: uuid.UUID):
        return _detail(db, cases.get_case(db, kind, case_id))

    @part.patch("/{case_id}", response_model=CaseDetail, name=f"edit_{kind}")
    def edit_case(db: Db, case_id: uuid.UUID, body: CaseEdit):
        changes = body.model_dump(exclude_unset=True)
        if empty := [k for k in ("title", "description", "severity") if k in changes and changes[k] is None]:
            raise AppError("value_required", f"These values cannot be empty: {empty}.", 422)
        return _detail(db, cases.edit(db, kind, case_id, changes))

    @part.post("/{case_id}/status", response_model=CaseDetail, name=f"set_{kind}_status")
    def set_case_status(db: Db, case_id: uuid.UUID, body: CaseStatusIn):
        return _detail(db, cases.set_status(db, kind, case_id, body.status, body.resolution))

    @part.post("/{case_id}/notes", status_code=201, response_model=NoteOut, name=f"add_{kind}_note")
    def add_note(db: Db, case_id: uuid.UUID, body: NoteIn):
        return cases.add_note(db, kind, case_id, body.text)

    @part.post("/{case_id}/findings", status_code=201, response_model=FindingOut, name=f"add_{kind}_finding",
               summary="Record a conclusion of the analyst")
    def add_finding(db: Db, case_id: uuid.UUID, body: FindingIn):
        return cases.add_finding(db, kind, case_id, body.model_dump())

    @part.post("/{case_id}/links", status_code=201, response_model=LinkOut, name=f"add_{kind}_link",
               summary="Link an alert, flow, host or investigation")
    def add_link(db: Db, case_id: uuid.UUID, body: LinkIn):
        """Linking the same record again returns the existing link. Only incidents can link investigations."""
        if isinstance(body.id, int) != (body.kind in ("flow", "host")):
            raise AppError("invalid_id", "Flows and hosts have a number as id, alerts and investigations a UUID.", 422)
        return cases.link(db, kind, case_id, body.kind, body.id)

    @part.delete("/{case_id}/links/{link_id}", status_code=204, name=f"remove_{kind}_link")
    def remove_link(db: Db, case_id: uuid.UUID, link_id: int):
        cases.unlink(db, kind, case_id, link_id)

    @part.post("/{case_id}/evidence/files", status_code=201, response_model=EvidenceOut, name=f"add_{kind}_evidence_file",
               summary="Attach a file as evidence")
    def add_evidence_file(db: Db, case_id: uuid.UUID, file: Annotated[UploadFile, File()],
                          title: Annotated[str | None, Form(max_length=200)] = None, description: Annotated[str, Form(max_length=20_000)] = ""):
        """The file is stored unchanged and read-only, with its SHA-256. It is never opened or executed."""
        return cases.add_file(db, kind, case_id, file.file, file.filename, title, description)

    @part.post("/{case_id}/evidence/references", status_code=201, response_model=EvidenceOut, name=f"add_{kind}_evidence_reference",
               summary="Use a stored record as evidence")
    def add_evidence_reference(db: Db, case_id: uuid.UUID, body: EvidenceReferenceIn):
        return cases.add_reference(db, kind, case_id, body.kind, body.id, body.title, body.description)

    @part.get("/{case_id}/evidence/{evidence_id}/verify", name=f"verify_{kind}_evidence", summary="Compare the file with its recorded hash")
    def verify_evidence(db: Db, case_id: uuid.UUID, evidence_id: uuid.UUID) -> dict[str, Any]:
        return cases.verify_evidence(db, cases.get_evidence(db, kind, case_id, evidence_id))

    @part.get("/{case_id}/evidence/{evidence_id}/download", response_class=FileResponse, name=f"download_{kind}_evidence")
    def download_evidence(db: Db, case_id: uuid.UUID, evidence_id: uuid.UUID):
        file = cases.get_evidence(db, kind, case_id, evidence_id).file
        if file is None:
            raise Conflict("no_file", "This evidence refers to a stored record and has no file of its own.")
        return FileResponse(storage.resolve(file.area, file.relative_path), filename=file.original_filename, media_type="application/octet-stream",
                            headers={"X-Content-Type-Options": "nosniff"})

    @part.get("/{case_id}/history", response_model=Page[ActivityOut], name=f"read_{kind}_history")
    def read_history(db: Db, case_id: uuid.UUID, paging: Paging):
        """Every recorded action. GET /timeline?case_id= adds the related traffic."""
        cases.get_case(db, kind, case_id)
        return paginate(db, select(ActivityEvent).where(ActivityEvent.case_id == case_id), paging, {"created_at": ActivityEvent.created_at}, "created_at")

    return part


router.include_router(_routes("investigation", InvestigationIn))
router.include_router(_routes("incident", IncidentIn))
