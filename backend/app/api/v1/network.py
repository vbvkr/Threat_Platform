"""Packet captures, flow inspection, replay and live monitoring endpoints."""

import asyncio
import uuid
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, File, Form, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from pydantic import AwareDatetime
from sqlalchemy import select

from app.api.deps import Address, Db, Paging
from app.core.config import get_settings
from app.core.errors import NotFound
from app.database.listing import paginate
from app.database.session import session_scope
from app.models import (
    AnomalyResult,
    Capture,
    Explanation,
    InferenceRun,
    ModelVersion,
    MonitoringSession,
    NetworkFlow,
    Prediction,
)
from app.network import capture as live
from app.network import compatibility
from app.schemas.api import JobOut, Page
from app.schemas.ml import (
    AnomalyOut,
    CaptureAccepted,
    CaptureDetail,
    CaptureOut,
    ExplanationSummary,
    FlowListItem,
    FlowSummary,
    LiveIn,
    ModelSummary,
    PredictionOut,
    ReplayIn,
    SessionOut,
)
from app.services import captures, monitoring

router = APIRouter()
capture_routes = APIRouter(prefix="/captures", tags=["Packet captures"])
flow_routes = APIRouter(prefix="/flows", tags=["Flow inspector"])
monitor_routes = APIRouter(prefix="/monitoring", tags=["Monitoring and replay"])
PUSH_SECONDS, MAX_PUSHED_FLOWS = 1.0, 100
FINISHED = ("completed", "stopped", "failed")


@capture_routes.post("", status_code=202, response_model=CaptureAccepted, summary="Upload a PCAP or PCAPNG file")
def upload_capture(
    db: Db, file: Annotated[UploadFile, File(description="PCAP or PCAPNG")], name: Annotated[str | None, Form(max_length=200)] = None
):
    """Stores the file and queues packet, protocol and flow analysis."""
    capture, job = captures.upload(db, file.file, file.filename, name)
    return {"capture": capture, "job": job}


@capture_routes.get("", response_model=Page[CaptureOut], summary="Capture history")
def list_captures(db: Db, paging: Paging, status: Literal["pending", "processing", "ready", "failed"] | None = None):
    stmt = select(Capture)
    if status:
        stmt = stmt.where(Capture.status == status)
    return paginate(db, stmt, paging, {"created_at": Capture.created_at, "name": Capture.name}, "created_at")


@capture_routes.get("/feature-compatibility", summary="Which model features a capture can reproduce")
def read_compatibility(db: Db) -> dict[str, Any]:
    return compatibility.matrix(db)


@capture_routes.get("/{capture_id}", response_model=CaptureDetail)
def read_capture(db: Db, capture_id: uuid.UUID):
    return captures.get_capture(db, capture_id)


@capture_routes.delete("/{capture_id}", status_code=204, summary="Delete a capture with its flows and replays")
def delete_capture(db: Db, capture_id: uuid.UUID):
    captures.delete(db, capture_id)


@capture_routes.post("/{capture_id}/analyse", status_code=202, response_model=JobOut, summary="Retry a failed analysis")
def retry_capture(db: Db, capture_id: uuid.UUID):
    return captures.retry_analysis(db, capture_id)


@capture_routes.get("/{capture_id}/packets", summary="Dissect packets")
def read_packets(
    db: Db, capture_id: uuid.UUID, offset: Annotated[int, Query(ge=0, le=captures.MAX_PACKET_OFFSET)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict[str, Any]:
    """Header fields of each layer. Payload content is not returned, only its size."""
    capture = captures.get_capture(db, capture_id)
    return {"capture_id": capture_id, "offset": offset, "limit": limit, "packet_count": capture.packet_count,
            "packets": captures.read_packets(capture, offset, limit)}


@flow_routes.get("", response_model=Page[FlowListItem])
def list_flows(
    db: Db,
    paging: Paging,
    capture_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None,
    protocol: Annotated[str | None, Query(max_length=16)] = None,
    address: Address = None,
    port: Annotated[int | None, Query(ge=0, le=65535)] = None,
    predicted: Annotated[str | None, Query(max_length=100)] = None,
    anomalous: bool | None = None,
    time_from: AwareDatetime | None = None,
    time_to: AwareDatetime | None = None,
):
    """Without session_id, only flows of the original capture analysis are listed, not those of replays."""
    stmt = select(NetworkFlow)
    if session_id:
        stmt = stmt.where(NetworkFlow.session_id == session_id)
    else:
        stmt = stmt.where(NetworkFlow.session_id.is_(None))
    if capture_id:
        stmt = stmt.where(NetworkFlow.capture_id == capture_id)
    if protocol:
        stmt = stmt.where(NetworkFlow.protocol == protocol.upper())
    if address:
        stmt = stmt.where((NetworkFlow.src_ip == address) | (NetworkFlow.dst_ip == address))
    if port is not None:
        stmt = stmt.where((NetworkFlow.src_port == port) | (NetworkFlow.dst_port == port))
    if predicted:
        stmt = stmt.where(NetworkFlow.id.in_(_original_predictions(Prediction.flow_id).where(Prediction.predicted == predicted)))
    if anomalous is not None:
        stmt = stmt.where(NetworkFlow.id.in_(select(AnomalyResult.flow_id).where(AnomalyResult.is_anomaly.is_(anomalous))))
    if time_from:
        stmt = stmt.where(NetworkFlow.started_at >= time_from)
    if time_to:
        stmt = stmt.where(NetworkFlow.started_at < time_to)
    sortable = {"started_at": NetworkFlow.started_at, "duration_us": NetworkFlow.duration_us, "wire_bytes": NetworkFlow.wire_bytes}
    page = paginate(db, stmt, paging, sortable, "started_at")
    return {**page, "items": captures.with_results(db, page["items"])}


def _original_predictions(*columns):
    """Predictions of the first analysis. Historical re-analyses add others, which have their own endpoints."""
    return select(*columns).join(InferenceRun, Prediction.run_id == InferenceRun.id).where(InferenceRun.source != "reanalysis")


@flow_routes.get("/{flow_id}", summary="Everything known about one flow")
def inspect_flow(db: Db, flow_id: int) -> dict[str, Any]:
    """Sections without information are null, with the reason in `unavailable`."""
    flow = db.get(NetworkFlow, flow_id)
    if flow is None:
        raise NotFound("Flow", flow_id)
    prediction = db.scalar(_original_predictions(Prediction).where(Prediction.flow_id == flow_id))
    anomaly = db.scalar(select(AnomalyResult).where(AnomalyResult.flow_id == flow_id))
    model = db.get(ModelVersion, prediction.model_version_id) if prediction else None
    explanations = db.scalars(select(Explanation).where(Explanation.prediction_id == prediction.id)).all() if prediction else []
    capture = db.get(Capture, flow.capture_id) if flow.capture_id else None
    reason = flow.not_scored_reason or "no_compatible_model_was_active"
    related = db.scalars(
        select(NetworkFlow)
        .where(
            NetworkFlow.id != flow.id,
            NetworkFlow.session_id.is_not_distinct_from(flow.session_id),
            NetworkFlow.capture_id.is_not_distinct_from(flow.capture_id),
            NetworkFlow.src_ip.in_([flow.src_ip, flow.dst_ip]),
            NetworkFlow.dst_ip.in_([flow.src_ip, flow.dst_ip]),
        )
        .order_by(NetworkFlow.started_at)
        .limit(20)
    ).all()
    return {
        "flow": FlowSummary.model_validate(flow),
        "features": flow.features,
        "observations": flow.observations,
        "prediction": PredictionOut.model_validate(prediction) if prediction else None,
        "model": ModelSummary.model_validate(model) if model else None,
        "explanations": [ExplanationSummary.model_validate(e) for e in explanations],
        "anomaly": AnomalyOut.model_validate(anomaly) if anomaly else None,
        "source_capture": CaptureOut.model_validate(capture) if capture else None,
        "session_id": flow.session_id,
        "related_flows_between_same_hosts": captures.with_results(db, related),
        "unavailable": {
            **({} if prediction else {"prediction": reason}),
            **({} if anomaly else {"anomaly": reason}),
            **({} if capture else {"source_capture": "live_monitoring_does_not_store_packets"}),
        },
        "prediction_basis": compatibility.PREDICTION_BASIS if prediction else None,
    }


@monitor_routes.get("/availability", summary="Whether live capture is possible on this computer")
def read_availability() -> dict[str, Any]:
    return live.availability()


@monitor_routes.get("/interfaces")
def list_interfaces() -> list[dict[str, Any]]:
    return live.interfaces()


@monitor_routes.post("/live", status_code=201, response_model=SessionOut, summary="Start live monitoring")
def start_live(db: Db, body: LiveIn):
    """Starts only on this explicit request. Monitor only networks you are authorised to inspect."""
    return monitoring.manager.start(db, body.interface, body.idle_timeout_seconds, body.max_seconds)


@monitor_routes.post("/live/{session_id}/stop", response_model=SessionOut)
def stop_live(db: Db, session_id: uuid.UUID):
    return monitoring.manager.stop(db, session_id)


@monitor_routes.post("/replays", status_code=202, response_model=SessionOut, summary="Replay a stored capture offline")
def start_replay(db: Db, body: ReplayIn):
    """Reads the file locally through the same pipeline as live traffic. Nothing is sent to a network."""
    return captures.start_replay(db, body.capture_id, body.speed)


@monitor_routes.get("/sessions", response_model=Page[SessionOut], summary="Monitoring and replay history")
def list_sessions(db: Db, paging: Paging, kind: Literal["live", "replay"] | None = None):
    stmt = select(MonitoringSession)
    if kind:
        stmt = stmt.where(MonitoringSession.kind == kind)
    return paginate(db, stmt, paging, {"created_at": MonitoringSession.created_at}, "created_at")


@monitor_routes.get("/sessions/{session_id}", response_model=SessionOut)
def read_session(db: Db, session_id: uuid.UUID):
    return monitoring.get_session(db, session_id)


@monitor_routes.get("/sessions/{session_id}/provisional-flows", summary="Unfinished flows of the running live session")
def read_provisional(db: Db, session_id: uuid.UUID, limit: Annotated[int, Query(ge=1, le=500)] = 100) -> dict[str, Any]:
    monitoring.get_session(db, session_id)
    return {"session_id": session_id, "flows": monitoring.manager.provisional_flows(session_id, limit)}


def _snapshot(session_id: uuid.UUID, after: int) -> dict[str, Any] | None:
    """Current state and the flows completed since the last message."""
    with session_scope() as session:
        record = session.get(MonitoringSession, session_id)
        if record is None:
            return None
        rows = session.execute(
            select(NetworkFlow, Prediction, AnomalyResult)
            .outerjoin(Prediction, Prediction.flow_id == NetworkFlow.id)
            .outerjoin(AnomalyResult, AnomalyResult.flow_id == NetworkFlow.id)
            .where(NetworkFlow.session_id == session_id, NetworkFlow.id > after)
            .order_by(NetworkFlow.id)
            .limit(MAX_PUSHED_FLOWS)
        ).all()
        return jsonable_encoder({
            "type": "update",
            "session": SessionOut.model_validate(record),
            "completed_flows": [
                {
                    **FlowSummary.model_validate(flow).model_dump(),
                    "prediction": {"id": p.id, "predicted": p.predicted, "confidence": p.confidence} if p else None,
                    "anomaly": {"id": a.id, "score": a.score, "threshold": a.threshold, "is_anomaly": a.is_anomaly} if a else None,
                }
                for flow, p, a in rows
            ],
            "more_flows_waiting": len(rows) == MAX_PUSHED_FLOWS,
        })


@monitor_routes.websocket("/sessions/{session_id}/updates")
async def session_updates(socket: WebSocket, session_id: uuid.UUID, after: int = 0):
    """Pushes statistics and newly completed flows until the session ends. `after` resumes from a flow id."""
    origin = socket.headers.get("origin")
    if origin and origin not in get_settings().cors_origin_list and urlsplit(origin).netloc != socket.headers.get("host"):
        await socket.close(code=1008, reason="This origin may not connect.")
        return
    await socket.accept()
    try:
        while True:
            message = await run_in_threadpool(_snapshot, session_id, after)
            if message is None:
                await socket.close(code=4404, reason="The session was not found.")
                return
            await socket.send_json(message)
            if message["completed_flows"]:
                after = message["completed_flows"][-1]["id"]
            if message["more_flows_waiting"]:
                continue
            if message["session"]["status"] in FINISHED:
                await socket.close()
                return
            await asyncio.sleep(PUSH_SECONDS)
    except WebSocketDisconnect:
        return


for part in (capture_routes, flow_routes, monitor_routes):
    router.include_router(part)
