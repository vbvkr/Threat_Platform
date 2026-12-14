"""Packet capture uploads, analysis and offline replay."""

import os
import time
import uuid
from itertools import islice
from pathlib import Path
from typing import Any, BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.database.session import session_scope
from app.models import AnomalyResult, Capture, HistoricalAnalysis, InferenceRun, Job, MonitoringSession, Prediction, StoredFile
from app.network.flows import CAPTURE_END
from app.network.packets import LINK_TYPES, CaptureFile, detect_format, dissect
from app.schemas.ml import FlowListItem
from app.services import cases, jobs
from app.services.flow_pipeline import FlowPipeline, clear_previous
from app.services.flow_time import to_datetime

SUFFIXES = {".pcap", ".pcapng", ".cap"}
MAX_PACKET_OFFSET = 200_000
EXPIRE_EVERY_US = 5_000_000
MAX_REPLAY_PAUSE = 1.0


def with_results(session: Session, flows) -> list[FlowListItem]:
    """The flows of one page with their class and anomaly result. Historical re-analyses are not mixed in."""
    ids = [f.id for f in flows]
    original = InferenceRun.source != "reanalysis"
    predictions = {i: (c, p) for i, c, p in session.execute(
        select(Prediction.flow_id, Prediction.predicted, Prediction.confidence).join(InferenceRun, Prediction.run_id == InferenceRun.id)
        .where(Prediction.flow_id.in_(ids), original))}
    anomalies = dict(session.execute(
        select(AnomalyResult.flow_id, AnomalyResult.is_anomaly).join(InferenceRun, AnomalyResult.run_id == InferenceRun.id)
        .where(AnomalyResult.flow_id.in_(ids), original)).all())
    items = []
    for flow in flows:
        item = FlowListItem.model_validate(flow)
        item.predicted, item.confidence = predictions.get(flow.id, (None, None))
        item.is_anomaly = anomalies.get(flow.id)
        items.append(item)
    return items


def get_capture(session: Session, capture_id: uuid.UUID) -> Capture:
    capture = session.get(Capture, capture_id)
    if capture is None:
        raise NotFound("Capture", capture_id)
    return capture


def capture_path(capture: Capture) -> Path:
    path = storage.resolve(capture.file.area, capture.file.relative_path)
    if not path.is_file():
        raise AppError("file_missing", "The stored capture file is missing from disk.", 410)
    return path


def upload(session: Session, stream: BinaryIO, filename: str | None, name: str | None) -> tuple[Capture, Job]:
    safe_name = storage.sanitise_filename(filename, "capture")
    if Path(safe_name).suffix.lower() not in SUFFIXES:
        raise AppError("unsupported_format", "Only .pcap, .pcapng and .cap files are supported.", 415)
    temporary, size, sha256 = storage.receive_stream(stream, get_settings().max_capture_mb * 1024 * 1024)
    final: Path | None = None
    try:
        kind = detect_format(temporary)
        same = session.scalar(
            select(Capture).join(StoredFile, Capture.file_id == StoredFile.id).where(StoredFile.sha256 == sha256)
        )
        if same:
            raise Conflict("duplicate_file", "This exact capture is already stored.", {"capture_id": same.id})
        relative = f"{uuid.uuid4().hex}/{safe_name}"
        final = storage.resolve("pcap", relative)
        final.parent.mkdir(parents=True)
        os.replace(temporary, final)
        file = StoredFile(
            area="pcap", relative_path=relative, original_filename=safe_name, format=kind, size_bytes=size, sha256=sha256
        )
        capture = Capture(name=(name or "").strip() or Path(safe_name).stem, file=file)
        session.add(capture)
        session.flush()
        job = jobs.enqueue(session, "capture_analyse", {"capture_id": str(capture.id)})
        session.commit()
    except BaseException:
        session.rollback()
        temporary.unlink(missing_ok=True)
        if final is not None and final.parent.exists():
            storage.remove_tree("pcap", final.parent.name)
        raise
    return capture, job


def _busy(session: Session, capture_id: uuid.UUID) -> bool:
    active = session.scalars(select(Job).where(Job.status.in_(jobs.ACTIVE)))
    return any(job.payload.get("capture_id") == str(capture_id) for job in active)


def retry_analysis(session: Session, capture_id: uuid.UUID) -> Job:
    capture = get_capture(session, capture_id)
    if capture.status == "ready":
        message = "The capture is analysed. Start a replay to analyse it again; earlier results are kept."
        raise Conflict("already_analysed", message)
    if _busy(session, capture_id):
        raise Conflict("already_running", "This capture is already being processed.")
    capture.status, capture.status_message = "pending", None
    job = jobs.enqueue(session, "capture_analyse", {"capture_id": str(capture_id)})
    session.commit()
    return job


def delete(session: Session, capture_id: uuid.UUID) -> None:
    capture = get_capture(session, capture_id)
    if _busy(session, capture_id):
        raise Conflict("capture_busy", "Cancel or wait for the running jobs of this capture first.")
    cases.refuse_if_protected(session, "capture", capture_id)
    file = capture.file
    comparisons = session.scalars(select(StoredFile).join(HistoricalAnalysis, HistoricalAnalysis.changes_file_id == StoredFile.id).where(
        HistoricalAnalysis.capture_id == capture_id)).all()
    session.delete(capture)
    session.flush()
    for stored in (file, *comparisons):
        session.delete(stored)
    session.commit()
    storage.remove_tree("pcap", file.relative_path.split("/")[0])
    for stored in comparisons:
        storage.remove_file(stored.area, stored.relative_path)


def read_packets(capture: Capture, offset: int, limit: int) -> list[dict[str, Any]]:
    source = CaptureFile(capture_path(capture), offset + limit)
    window = islice(iter(source), offset, offset + limit)
    return [{"number": offset + i + 1, **dissect(raw)} for i, raw in enumerate(window)]


def _run(source: CaptureFile, pipeline: FlowPipeline, progress, message: str, speed: float | None = None, publish=None) -> None:
    """Feed a file through the pipeline. Expiry follows capture time, so results never depend on processing speed."""
    last_expiry = previous = None
    published = time.monotonic()
    for raw in source:
        if speed and previous is not None and raw.time_us > previous:
            time.sleep(min((raw.time_us - previous) / 1e6 / speed, MAX_REPLAY_PAUSE))
        previous = raw.time_us
        pipeline.process(raw)
        if last_expiry is None or raw.time_us - last_expiry > EXPIRE_EVERY_US:
            pipeline.expire(raw.time_us)
            last_expiry = raw.time_us
        if speed or source.packets % 2000 == 0:
            progress(source.position, source.size, message)
        if publish and time.monotonic() - published > 1:
            published = time.monotonic()
            pipeline.flush()
            publish()


def _reading_report(source: CaptureFile) -> dict[str, Any]:
    return {
        "file_truncated": source.truncated,
        "packet_limit_reached": source.limit_reached,
        "reader_error": source.error,
    }


def analyse(capture_id: uuid.UUID, job_id: uuid.UUID, progress) -> dict[str, Any]:
    with session_scope() as session:
        capture = get_capture(session, capture_id)
        clear_previous(session, capture=capture)
        capture.status, capture.status_message = "processing", None
        path = capture_path(capture)
    source = CaptureFile(path, get_settings().max_capture_packets)
    pipeline = FlowPipeline("capture", capture_id=capture_id, job_id=job_id)
    _run(source, pipeline, progress, "Reading packets")
    if source.packets == 0 and (source.error or source.truncated):
        raise AppError("invalid_capture", "The capture contains no readable packets.", 422)
    progress(None, None, "Storing flows")
    details = {**pipeline.finish(CAPTURE_END), **_reading_report(source), "link_types": _link_types(path)}
    with session_scope() as session:
        capture = get_capture(session, capture_id)
        capture.packet_count, capture.flow_count = source.packets, pipeline.stored
        if source.packets:
            capture.first_packet_at = to_datetime(pipeline.stats.first)
            capture.last_packet_at = to_datetime(pipeline.stats.last)
        capture.details, capture.status = details, "ready"
    return {
        "capture_id": str(capture_id),
        "packets": source.packets,
        "flows": pipeline.stored,
        "scored_flows": pipeline.scored,
    }


def _link_types(path: Path) -> list[str]:
    found = {raw.link_type for raw in CaptureFile(path, 1000)}
    return sorted(LINK_TYPES.get(t, f"unsupported ({t})") for t in found)


def start_replay(session: Session, capture_id: uuid.UUID, speed: float | None) -> MonitoringSession:
    capture = get_capture(session, capture_id)
    if capture.status != "ready":
        message = "The capture must be analysed successfully before it can be replayed."
        raise Conflict("not_analysed", message, {"status": capture.status})
    record = MonitoringSession(
        kind="replay", capture_id=capture_id, settings={"speed": speed, "capture_name": capture.name}
    )
    session.add(record)
    session.flush()
    payload = {"session_id": str(record.id), "capture_id": str(capture_id)}
    record.job_id = jobs.enqueue(session, "capture_replay", payload).id
    session.commit()
    return record


def replay(session_id: uuid.UUID, job_id: uuid.UUID, progress, model_id: uuid.UUID | None = None,
           rule_version_ids: list[uuid.UUID] | None = None) -> dict[str, Any]:
    """Re-analyse a stored capture locally. Packets are read from disk and never sent to a network."""
    with session_scope() as session:
        record = session.get(MonitoringSession, session_id)
        if record is None:
            raise NotFound("Monitoring session", session_id)
        clear_previous(session, monitoring=record)
        record.status, record.started_at = "running", utcnow()
        capture, speed = get_capture(session, record.capture_id), record.settings.get("speed")
        path, capture_id = capture_path(capture), capture.id
    source = CaptureFile(path, get_settings().max_capture_packets)
    pipeline = FlowPipeline("replay", capture_id=capture_id, session_id=session_id, job_id=job_id, model_id=model_id,
                            rule_version_ids=rule_version_ids)

    def publish(status: str = "running", statistics: dict | None = None) -> None:
        with session_scope() as session:
            record = session.get(MonitoringSession, session_id)
            record.statistics, record.status = statistics or pipeline.statistics(), status
            if status != "running":
                record.ended_at = utcnow()

    _run(source, pipeline, progress, "Replaying packets", speed, publish)
    final = {**pipeline.finish(CAPTURE_END), **_reading_report(source)}
    publish("completed", final)
    return {
        "session_id": str(session_id),
        "packets": source.packets,
        "flows": pipeline.stored,
        "flows_sha256": final["flows_sha256"],
    }
