"""Live monitoring of one authorised local interface, started and stopped by the user."""

import logging
import os
import queue
import threading
import time
import uuid

import psutil
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.database.session import session_scope
from app.models import DetectionRun, InferenceRun, MonitoringSession
from app.network import capture as live
from app.network.flows import STOPPED
from app.services.flow_pipeline import FlowPipeline
from app.services.flow_time import to_datetime

logger = logging.getLogger(__name__)
PUBLISH_SECONDS, WINDOW_SECONDS = 1.0, 5.0


class LiveWorker(threading.Thread):
    """Consumes one packet source until it is stopped, fails or reaches its time limit."""

    def __init__(self, session_id: uuid.UUID, source, idle_timeout: int, max_seconds: int):
        super().__init__(name=f"live-{session_id}", daemon=True)
        self.session_id, self.source, self.max_seconds = session_id, source, max_seconds
        self.pipeline = FlowPipeline(
            "live",
            session_id=session_id,
            max_flows=get_settings().live_max_flows,
            idle_timeout_us=idle_timeout * 1_000_000,
        )
        self._stop_event, self._lock = threading.Event(), threading.Lock()

    def run(self) -> None:
        status, error = "stopped", None
        try:
            if self._consume():
                status = "completed"
        except AppError as exc:
            status, error = "failed", exc.message
        except Exception:
            logger.exception("Live monitoring failed")
            status, error = "failed", "Monitoring stopped because of an unexpected error. See the server log."
        try:
            self.source.stop()
        except Exception:
            logger.exception("The capture did not stop cleanly")
        try:
            with self._lock:
                final = self.pipeline.finish(STOPPED, "failed" if status == "failed" else "completed", error)
                self._publish(status, final, error)
        except Exception:
            logger.exception("The final state of session %s could not be stored", self.session_id)

    def _consume(self) -> bool:
        """Return True when the time limit ended the session."""
        started = published = checked = time.monotonic()
        while not self._stop_event.is_set():
            try:
                raw = self.source.queue.get(timeout=0.2)
            except queue.Empty:
                raw = None
            now = time.monotonic()
            with self._lock:
                if raw is not None:
                    self.pipeline.process(raw)
                if now - published >= PUBLISH_SECONDS:
                    published = now
                    self.pipeline.expire(int(time.time() * 1e6))
                    self.pipeline.flush()
                    if now - checked >= WINDOW_SECONDS:
                        checked = now
                        self.pipeline.evaluate_windows()
                    self._publish("running")
                    self.source.check()
            if now - started > self.max_seconds:
                return True
        return False

    def _publish(self, status: str, statistics: dict | None = None, error: str | None = None) -> None:
        values = {
            **(statistics or self.pipeline.statistics()),
            "dropped_packets": self.source.dropped,
            "queued_packets": self.source.queue.qsize(),
        }
        with session_scope() as session:
            record = session.get(MonitoringSession, self.session_id)
            record.statistics, record.status, record.error_message = values, status, error
            if status != "running":
                record.ended_at = utcnow()

    def stop(self) -> None:
        self._stop_event.set()
        self.join(timeout=30)

    def provisional_flows(self, limit: int) -> list[dict]:
        """Flows still in progress. They are shown, but never scored."""
        with self._lock:
            flows = list(self.pipeline.table.active.values())[-limit:]
            return [
                {
                    "src_ip": f.src,
                    "dst_ip": f.dst,
                    "src_port": f.src_port,
                    "dst_port": f.dst_port,
                    "protocol": f.protocol_name,
                    "started_at": to_datetime(f.start),
                    "duration_us": f.duration,
                    "fwd_packets": f.sizes[True].n,
                    "bwd_packets": f.sizes[False].n,
                    "fwd_bytes": f.sizes[True].total,
                    "bwd_bytes": f.sizes[False].total,
                    "provisional": True,
                }
                for f in reversed(flows)
            ]


class MonitoringManager:
    def __init__(self):
        self._worker: LiveWorker | None = None
        self._lock = threading.Lock()

    def start(
        self, session: Session, interface: str, idle_timeout: int, max_seconds: int, source=None
    ) -> MonitoringSession:
        """`source` replaces the network interface in tests."""
        with self._lock:
            if self._worker and self._worker.is_alive():
                details = {"session_id": self._worker.session_id}
                raise Conflict("already_monitoring", "A live session is already running.", details)
            if source is None:
                source = self._interface_source(interface)
            record = MonitoringSession(
                kind="live",
                status="running",
                interface=interface,
                started_at=utcnow(),
                settings={"idle_timeout_seconds": idle_timeout, "max_seconds": max_seconds, "api_pid": os.getpid()},
            )
            session.add(record)
            try:
                session.commit()
            except IntegrityError as exc:
                session.rollback()
                raise Conflict("already_monitoring", "Another server process is already monitoring.") from exc
            try:
                source.start()
                worker = LiveWorker(record.id, source, idle_timeout, max_seconds)
            except BaseException as exc:
                source.stop()
                record.status, record.ended_at = "failed", utcnow()
                record.error_message = exc.message if isinstance(exc, AppError) else type(exc).__name__
                session.commit()
                raise
            worker.start()
            self._worker = worker
            return record

    @staticmethod
    def _interface_source(interface: str) -> live.LiveSource:
        state = live.availability()
        if not state["available"]:
            raise AppError("capture_unavailable", " ".join(state["problems"]), 503, state)
        if interface not in {i["name"] for i in live.interfaces()}:
            raise NotFound("Interface", interface)
        return live.LiveSource(interface, get_settings().live_queue_packets)

    def stop(self, session: Session, session_id: uuid.UUID) -> MonitoringSession:
        record = get_session(session, session_id)
        worker = self._worker
        if worker is None or worker.session_id != session_id or not worker.is_alive():
            raise Conflict("not_running", "This live session is not running.")
        worker.stop()
        session.refresh(record)
        return record

    def provisional_flows(self, session_id: uuid.UUID, limit: int) -> list[dict]:
        worker = self._worker
        running = worker and worker.session_id == session_id and worker.is_alive()
        return worker.provisional_flows(limit) if running else []

    def shutdown(self) -> None:
        if self._worker and self._worker.is_alive():
            self._worker.stop()


manager = MonitoringManager()


def get_session(session: Session, session_id: uuid.UUID) -> MonitoringSession:
    record = session.get(MonitoringSession, session_id)
    if record is None:
        raise NotFound("Monitoring session", session_id)
    return record


def close_abandoned() -> None:
    """Mark live sessions of a server that no longer exists as failed."""
    with session_scope() as session:
        stale = select(MonitoringSession).where(MonitoringSession.kind == "live", MonitoringSession.status == "running")
        for record in session.scalars(stale):
            pid = record.settings.get("api_pid")
            if pid is None or pid == os.getpid() or not psutil.pid_exists(pid):
                record.status, record.ended_at = "failed", utcnow()
                record.error_message = "The server stopped while this session was running."
                for model in (InferenceRun, DetectionRun):
                    for run in session.scalars(select(model).where(model.session_id == record.id, model.status == "running")):
                        run.status, run.error_message, run.completed_at = "failed", record.error_message, utcnow()
