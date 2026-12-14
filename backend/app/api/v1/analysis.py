"""Hosts, topology, threat hunting, timeline and analytics."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Query, Response
from pydantic import AwareDatetime
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import Address, Db, Paging
from app.core.errors import AppError
from app.database.listing import paginate
from app.detection.conditions import OPERATOR_HELP, describe_fields
from app.models import Host, HostObservation, NetworkFlow, SearchExecution, SavedSearch
from app.schemas.api import Page
from app.schemas.ml import FlowListItem, FlowSummary
from app.schemas.soc import (
    AlertOut,
    DetectionSource,
    DetectionSummary,
    HostDetail,
    HostOut,
    HuntExportIn,
    HuntIn,
    SavedSearchIn,
    SavedSearchOut,
    SearchExecutionOut,
    Severity,
)
from app.services import analytics, assets, captures, hunting, monitoring, reports, timeline, topology
from app.services.hunting import HuntQuery

router = APIRouter()
host_routes = APIRouter(prefix="/hosts", tags=["Assets"])
topology_routes = APIRouter(prefix="/topology", tags=["Topology"])
hunting_routes = APIRouter(prefix="/hunting", tags=["Threat hunting"])
timeline_routes = APIRouter(prefix="/timeline", tags=["Timeline"])
analytics_routes = APIRouter(prefix="/analytics", tags=["Analytics"])
ENTITY_SCHEMA = {"flows": FlowSummary, "detections": DetectionSummary, "alerts": AlertOut, "hosts": HostOut}
TEXT_ID = Annotated[str, Path(max_length=36)]


# ---------------------------------------------------------------- hosts and topology

@host_routes.get("", response_model=Page[HostOut], summary="Passively observed hosts")
def list_hosts(db: Db, paging: Paging, capture_id: uuid.UUID | None = None, session_id: uuid.UUID | None = None, address: Address = None,
               identity: Annotated[str | None, Query(max_length=255, description="Exact MAC address or host name")] = None):
    """A host is an address within one capture or live session. The same address elsewhere is a separate entry."""
    stmt = select(Host)
    if capture_id:
        stmt = stmt.where(Host.capture_id == capture_id)
    if session_id:
        stmt = stmt.where(Host.session_id == session_id)
    if address:
        stmt = stmt.where(Host.ip == address)
    if identity:
        stmt = stmt.where(Host.id.in_(select(HostObservation.host_id).where(HostObservation.value == identity.lower())))
    sortable = {"last_seen": Host.last_seen, "first_seen": Host.first_seen, "ip": Host.ip, "wire_bytes": Host.wire_bytes,
                "flows_as_source": Host.flows_as_source, "flows_as_destination": Host.flows_as_destination}
    return paginate(db, stmt, paging, sortable, "last_seen")


@host_routes.get("/{host_id}", response_model=HostDetail)
def read_host(db: Db, host_id: int):
    """Only observed facts. Operating systems and services are not guessed."""
    host = assets.get_host(db, host_id)
    return {**HostOut.model_validate(host).model_dump(), "related": assets.describe(db, host)}


@host_routes.get("/{host_id}/flows", response_model=Page[FlowListItem])
def host_flows(db: Db, host_id: int, paging: Paging):
    F = NetworkFlow
    page = paginate(db, assets.flows_of(assets.get_host(db, host_id)), paging, {"started_at": F.started_at, "wire_bytes": F.wire_bytes}, "started_at")
    return {**page, "items": captures.with_results(db, page["items"])}


@topology_routes.get("", summary="Nodes and edges for Cytoscape.js")
def read_topology(
    db: Db, capture_id: uuid.UUID | None = None, session_id: uuid.UUID | None = None, time_from: AwareDatetime | None = None,
    time_to: AwareDatetime | None = None, address: Address = None,
    depth: Annotated[int, Query(ge=1, le=3, description="Steps around the address")] = 1, suspicious_only: bool = False,
    protocol: Annotated[str | None, Query(max_length=16)] = None, max_edges: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    """Needs a capture or a session. Dataset rows have no addresses and therefore no topology."""
    if (capture_id is None) == (session_id is None):
        raise AppError("one_source", "Choose either a capture or a session.", 422)
    captures.get_capture(db, capture_id) if capture_id else monitoring.get_session(db, session_id)
    return topology.graph(db, capture_id, session_id, time_from, time_to, address, depth, suspicious_only, protocol, max_edges)


# ---------------------------------------------------------------- hunting

def _page(db: Session, result: dict[str, Any]) -> dict[str, Any]:
    if result["entity"] == "flows":
        return {**result, "items": captures.with_results(db, result["items"])}
    schema = ENTITY_SCHEMA[result["entity"]]
    return {**result, "items": [schema.model_validate(r) for r in result["items"]]}


@hunting_routes.get("/fields", summary="Entities, fields, operators and sort columns for the query builder")
def read_fields() -> dict[str, Any]:
    return {"entities": {e: {"fields": describe_fields(f), "sort": list(hunting.SORTS[e])} for e, f in hunting.FIELDS.items()},
            "operators": OPERATOR_HELP, "max_export": hunting.MAX_EXPORT}


@hunting_routes.post("/search", summary="Run a structured query")
def search(db: Db, body: HuntIn) -> dict[str, Any]:
    """Returns the usual page with `entity` and `milliseconds`. Items look like those of the entity's list endpoint."""
    return _page(db, hunting.run(db, body.query, body.page, body.page_size))


@hunting_routes.post("/export", response_class=Response, summary="Export a query as CSV")
def export(db: Db, body: HuntExportIn):
    """At most 50,000 records. The header X-Export-Truncated tells whether more exist."""
    rows, truncated = hunting.export_rows(db, body.query)
    if body.query.entity == "hosts":
        columns = ["ip", "hostnames", "mac_addresses", "first_seen", "last_seen", "flows_as_source", "flows_as_destination", "wire_bytes",
                   "capture_id", "session_id", "id"]
        values = reports.host_rows(rows)
    else:
        records = [ENTITY_SCHEMA[body.query.entity].model_validate(r).model_dump() for r in rows]
        if body.query.entity == "alerts":
            kept = ("source", "detection_type", "confidence", "score", "threshold", "src_ip", "dst_ip", "dst_port", "protocol", "capture_id", "session_id", "flow_id")
            records = [{**{k: v for k, v in r.items() if k != "detection"}, **{k: r["detection"][k] for k in kept}} for r in records]
        columns = list(records[0]) if records else ["no records"]
        values = [list(r.values()) for r in records]
    return Response(reports.csv_bytes(columns, values), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="hunt-{body.query.entity}.csv"', "X-Export-Truncated": str(truncated).lower()})


@hunting_routes.get("/history", response_model=Page[SearchExecutionOut])
def read_history(db: Db, paging: Paging, saved_search_id: uuid.UUID | None = None):
    stmt = select(SearchExecution)
    if saved_search_id:
        stmt = stmt.where(SearchExecution.saved_search_id == saved_search_id)
    return paginate(db, stmt, paging, {"created_at": SearchExecution.created_at}, "created_at")


@hunting_routes.get("/saved-searches", response_model=Page[SavedSearchOut])
def list_saved(db: Db, paging: Paging):
    return paginate(db, select(SavedSearch), paging, {"updated_at": SavedSearch.updated_at, "name": SavedSearch.name}, "updated_at")


@hunting_routes.post("/saved-searches", status_code=201, response_model=SavedSearchOut)
def create_saved(db: Db, body: SavedSearchIn):
    return hunting.save(db, body.name, body.description, body.query)


@hunting_routes.get("/saved-searches/{search_id}", response_model=SavedSearchOut)
def read_saved(db: Db, search_id: uuid.UUID):
    return hunting.get_saved(db, search_id)


@hunting_routes.put("/saved-searches/{search_id}", response_model=SavedSearchOut)
def replace_saved(db: Db, search_id: uuid.UUID, body: SavedSearchIn):
    return hunting.save(db, body.name, body.description, body.query, search_id)


@hunting_routes.delete("/saved-searches/{search_id}", status_code=204)
def delete_saved(db: Db, search_id: uuid.UUID):
    db.delete(hunting.get_saved(db, search_id))
    db.commit()


@hunting_routes.post("/saved-searches/{search_id}/run", summary="Run a saved search")
def run_saved(db: Db, search_id: uuid.UUID, page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
              page_size: Annotated[int, Query(ge=1, le=200)] = 25) -> dict[str, Any]:
    saved = hunting.get_saved(db, search_id)
    return _page(db, hunting.run(db, HuntQuery.model_validate(saved.query), page, page_size, saved.id))


@hunting_routes.get("/connections/{kind}/{record_id}", summary="Connected records as Cytoscape.js elements")
def read_connections(db: Db, kind: Literal["host", "flow", "alert", "investigation", "incident"], record_id: TEXT_ID,
                     limit: Annotated[int, Query(ge=1, le=200, description="Records per kind")] = 50) -> dict[str, Any]:
    """Follows host, flow, prediction, detection, alert, investigation and incident."""
    try:
        identifier = int(record_id) if kind in ("host", "flow") else uuid.UUID(record_id)
        if isinstance(identifier, int) and not 0 < identifier < 2**63:
            raise ValueError
    except ValueError as exc:
        raise AppError("invalid_id", "Flows and hosts have a number as id, other records a UUID.", 422) from exc
    return hunting.connections(db, kind, identifier, limit)


# ---------------------------------------------------------------- timeline and analytics

@timeline_routes.get("", summary="Detections, alerts and analyst actions in one order")
def read_timeline(
    db: Db, page: Annotated[int, Query(ge=1, le=1_000_000)] = 1, page_size: Annotated[int, Query(ge=1, le=200)] = 50,
    order: Literal["asc", "desc"] = "desc", category: Annotated[list[Literal[timeline.ALL]] | None, Query()] = None,
    severity: Severity | None = None, minimum_severity: Severity | None = None, address: Address = None, capture_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None, case_id: Annotated[uuid.UUID | None, Query(description="Investigation or incident")] = None,
    time_from: AwareDatetime | None = None, time_to: AwareDatetime | None = None, include_replays: bool = False,
) -> dict[str, Any]:
    """`occurred_at` is the time of the traffic or of the analyst's action, `recorded_at` the time of processing."""
    return timeline.read(db, page, page_size, order == "desc", category, severity, minimum_severity, address, capture_id, session_id, case_id,
                         time_from, time_to, include_replays)


def _window(time_from: AwareDatetime | None = None, time_to: AwareDatetime | None = None, origin: Literal["capture", "live"] | None = None,
            capture_id: uuid.UUID | None = None, session_id: uuid.UUID | None = None, source: DetectionSource | None = None,
            severity: Severity | None = None, detection_type: Annotated[str | None, Query(max_length=120)] = None) -> analytics.Window:
    return analytics.Window(time_from, time_to, origin, capture_id, session_id, source, severity, detection_type)


Window = Annotated[analytics.Window, Depends(_window)]


@analytics_routes.get("/overview", summary="Security command centre")
def read_overview(db: Db, window: Window) -> dict[str, Any]:
    result = analytics.overview(db, window)
    result["alerts"]["recent"] = [AlertOut.model_validate(a) for a in result["alerts"]["recent"]]
    return result


@analytics_routes.get("/trends", summary="Traffic, predictions, anomalies, detections and alerts over time")
def read_trends(db: Db, window: Window, interval: Literal["auto", "minute", "hour", "day", "week"] = "hour") -> dict[str, Any]:
    """`auto` chooses the shortest interval that gives at most 200 points. The answer names the interval."""
    return analytics.trends(db, window, interval)


@analytics_routes.get("/detections", summary="Detection frequency, alert decisions and most affected addresses")
def read_detection_statistics(db: Db, window: Window) -> dict[str, Any]:
    return analytics.detection_statistics(db, window)


@analytics_routes.get("/cases", summary="Investigation and incident statistics")
def read_case_statistics(db: Db) -> dict[str, Any]:
    return analytics.case_statistics(db)


@analytics_routes.get("/models", summary="Model behaviour on operational traffic")
def read_model_observations(db: Db, window: Window) -> dict[str, Any]:
    return analytics.model_observations(db, window)


@analytics_routes.get("/validations", summary="Results of recent validation runs")
def read_validation_statistics(db: Db, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict[str, Any]:
    return analytics.validation_statistics(db, limit)


for part in (host_routes, topology_routes, hunting_routes, timeline_routes, analytics_routes):
    router.include_router(part)
