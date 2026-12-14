"""One pipeline for capture analysis, replay and live monitoring:

packets -> bidirectional flows -> storage -> compatible classifier and anomaly detector -> detection engine.

Detection runs after the flows are stored, in its own transaction. If it fails, the traffic is still recorded.
"""

import hashlib
import json
import logging
import uuid
from collections import Counter
from typing import Any

import pandas as pd
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.base import utcnow
from app.database.session import session_scope
from app.detection.engine import DetectionEngine
from app.ml.artifacts import bundles
from app.models import (
    Alert,
    AlertGroup,
    Capture,
    CaseLink,
    DetectionEvent,
    DetectionRun,
    InferenceRun,
    ModelVersion,
    MonitoringSession,
    NetworkFlow,
)
from app.network.flows import FlowTable
from app.network.identity import IdentityCollector
from app.network.packets import PROTOCOLS, Packet, RawPacket, Undecodable, decode
from app.services import assets, registry
from app.services.flow_time import to_datetime
from app.services.inference import Scorer, store_anomalies

logger = logging.getLogger(__name__)
MAX_ADDRESSES, MAX_SECONDS, TIMELINE_POINTS = 20_000, 200_000, 120
FLUSH_FLOWS = 500



class TrafficStats:
    """Counters with fixed upper limits, so unusual traffic cannot exhaust memory."""

    def __init__(self):
        self.packets = self.wire_bytes = self.undecodable = 0
        self.network: Counter[str] = Counter()
        self.transport: Counter[str] = Counter()
        self.problems: Counter[str] = Counter()
        self.talkers: Counter[str] = Counter()
        self.seconds: Counter[int] = Counter()
        self.first = self.last = None

    def add(self, raw: RawPacket, network: str | None, packet: Packet | None, problem: str | None) -> None:
        self.packets += 1
        self.wire_bytes += raw.wire_length
        self.first = raw.time_us if self.first is None else min(self.first, raw.time_us)
        self.last = raw.time_us if self.last is None else max(self.last, raw.time_us)
        second = raw.time_us // 1_000_000
        if second in self.seconds or len(self.seconds) < MAX_SECONDS:
            self.seconds[second] += 1
        if problem:
            self.undecodable += 1
            self.problems[problem] += 1
            return
        self.network[network] += 1
        if packet:
            self.transport[PROTOCOLS.get(packet.protocol, f"IP {packet.protocol}")] += 1
            for address in (packet.src, packet.dst):
                if address in self.talkers or len(self.talkers) < MAX_ADDRESSES:
                    self.talkers[address] += raw.wire_length

    def timeline(self) -> dict[str, Any] | None:
        if self.first is None:
            return None
        start, end = min(self.seconds), max(self.seconds)
        step = max(1, -(-(end - start + 1) // TIMELINE_POINTS))
        points = [0] * ((end - start) // step + 1)
        for second, count in self.seconds.items():
            points[(second - start) // step] += count
        return {"starts_at": to_datetime(start * 1_000_000).isoformat(), "seconds_per_point": step, "packets": points}

    def as_dict(self) -> dict[str, Any]:
        duration = (self.last - self.first) / 1e6 if self.packets else 0.0
        return {
            "packets": self.packets,
            "wire_bytes": self.wire_bytes,
            "duration_seconds": round(duration, 6),
            "packets_per_second": round(self.packets / duration, 2) if duration else None,
            "bits_per_second": round(8 * self.wire_bytes / duration, 2) if duration else None,
            "network_protocols": dict(self.network.most_common(30)),
            "transport_protocols": dict(self.transport.most_common(30)),
            "undecodable_packets": self.undecodable,
            "undecodable_reasons": dict(self.problems.most_common(20)),
            "top_addresses_by_bytes": dict(self.talkers.most_common(10)),
            "timeline": self.timeline(),
        }


class FlowPipeline:
    def __init__(
        self,
        source: str,
        capture_id: uuid.UUID | None = None,
        session_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        max_flows: int = 100_000,
        idle_timeout_us: int | None = None,
        model_id: uuid.UUID | None = None,
        rule_version_ids: list[uuid.UUID] | None = None,
    ):
        """`model_id` replaces the active classifier and `rule_version_ids` the enabled rules, for validation runs."""
        self.source, self.capture_id, self.session_id, self.job_id = source, capture_id, session_id, job_id
        self.table, self.stats = FlowTable(max_flows, idle_timeout_us), TrafficStats()
        self.pending: list = []
        self.stored = self.scored = 0
        self.skipped: Counter[str] = Counter()
        self.terminations: Counter[str] = Counter()
        self.limit_reached = False
        self.digest = hashlib.sha256()
        self.run_id = self.scorer = self.detector = self.detector_id = None
        self._prepare_models(model_id)
        self.engine: DetectionEngine | None = DetectionEngine(source, capture_id, session_id, self.run_id, rule_version_ids)
        # A replay shows the hosts of its capture again, so it adds nothing to the inventory.
        self.identities = IdentityCollector() if source != "replay" else None
        self.detections: dict[str, Any] = self.engine.summary()

    def _prepare_models(self, model_id: uuid.UUID | None) -> None:
        """Use the models active for captures. Without one, flows are stored but nothing is predicted."""
        with session_scope() as session:
            classifier = registry.get_model(session, model_id) if model_id else registry.active_model(session, "capture-classifier")
            detector = registry.active_model(session, "capture-anomaly")
            self.models = {"classifier": self._describe(classifier), "anomaly_detector": self._describe(detector)}
            if classifier is None and detector is None:
                return
            if classifier is not None:
                self.scorer = Scorer(classifier, detector)
            else:
                self.detector_id, self.detector = detector.id, bundles.get(detector)
            run = InferenceRun(
                source=self.source,
                status="running",
                model_version_id=(classifier or detector).id,
                anomaly_model_id=detector.id if detector else None,
                job_id=self.job_id,
                capture_id=self.capture_id,
                session_id=self.session_id,
            )
            session.add(run)
            session.flush()
            self.run_id = run.id

    @staticmethod
    def _describe(model: ModelVersion | None) -> dict | None:
        return {"id": str(model.id), "name": model.name, "version": model.version} if model else None

    def process(self, raw: RawPacket) -> None:
        try:
            network, packet = decode(raw)
        except Undecodable as exc:
            self.stats.add(raw, None, None, exc.reason)
            return
        self.stats.add(raw, network, packet, None)
        if self.identities is not None:
            self.identities.observe(raw, network, packet)
        if packet is not None:
            self._collect(self.table.add(packet))

    def expire(self, now_us: int) -> None:
        self._collect(self.table.expire(now_us))

    def _collect(self, flows: list) -> None:
        self.pending.extend(flows)
        if len(self.pending) >= FLUSH_FLOWS:
            self.flush()

    def flush(self) -> None:
        """Store finished flows and score those the models support."""
        room = get_settings().max_capture_flows - self.stored
        if len(self.pending) > room:
            self.limit_reached = True
        flows, self.pending = self.pending[: max(0, room)], []
        identities = self.identities.take() if self.identities else {}
        if not flows and not identities:
            return
        with session_scope() as session:
            records, eligible = [], []
            for flow in flows:
                reason, features = flow.not_scored_reason, flow.features()
                self.terminations[flow.termination] += 1
                self._add_to_digest(flow, features)
                record = self._record(flow, features, reason)
                records.append(record)
                if reason:
                    self.skipped[reason] += 1
                else:
                    eligible.append((record, features))
            session.add_all(records)
            session.flush()
            if eligible and self.run_id:
                self._score(session, [r.id for r, _ in eligible], [f for _, f in eligible])
            if self.identities is not None:
                assets.update_hosts(session, self.capture_id, self.session_id, records, identities)
            stored_ids = [r.id for r in records]
        self.stored += len(flows)
        self._detect(lambda engine, session: engine.flows(session, stored_ids))

    def _detect(self, work) -> None:
        if self.engine is None:
            return
        try:
            with session_scope() as session:
                work(self.engine, session)
            self.detections = self.engine.summary()
        except Exception as exc:
            logger.exception("Detection failed; traffic is still recorded")
            message = f"Detection stopped after an unexpected {type(exc).__name__}. Later traffic was recorded but not checked by rules."
            self.detections = {**self.engine.finish("failed", message), "error": message}
            self.engine = None

    def evaluate_windows(self, final: bool = False) -> None:
        """Check time windows that new flows can have changed."""
        self._detect(lambda engine, session: engine.windows(session, final))

    def _record(self, flow, features: dict, reason: str | None) -> NetworkFlow:
        fwd, bwd = flow.sizes[True], flow.sizes[False]
        return NetworkFlow(
            capture_id=self.capture_id,
            session_id=self.session_id,
            src_ip=flow.src,
            dst_ip=flow.dst,
            src_port=flow.src_port,
            dst_port=flow.dst_port,
            protocol=flow.protocol_name,
            started_at=to_datetime(flow.start),
            ended_at=to_datetime(max(flow.start, flow.last)),
            duration_us=max(0, flow.duration),
            fwd_packets=fwd.n,
            bwd_packets=bwd.n,
            fwd_bytes=fwd.total,
            bwd_bytes=bwd.total,
            wire_bytes=flow.wire_bytes,
            termination=flow.termination,
            complete=reason != "incomplete_flow",
            not_scored_reason=reason,
            features=features,
            observations=flow.observations(),
        )

    def _add_to_digest(self, flow, features: dict) -> None:
        identity = [flow.src, flow.dst, flow.src_port, flow.dst_port, flow.protocol, flow.start, flow.termination, features]
        self.digest.update(json.dumps(identity, sort_keys=True).encode())

    def _score(self, session: Session, flow_ids: list[int], features: list[dict]) -> None:
        bundle = self.scorer.bundle if self.scorer else self.detector
        frame = pd.DataFrame(features, columns=bundle.features).astype(float)
        rows = range(self.scored, self.scored + len(frame))
        if self.scorer:
            proba, scores, missing = self.scorer.score(frame)
            self.scorer.store(session, self.run_id, frame, rows, proba, scores, missing, flow_ids)
        else:
            store_anomalies(
                session, self.run_id, self.detector, self.detector_id, frame, rows, self.detector.score(frame), flow_ids
            )
        self.scored += len(frame)

    def statistics(self) -> dict[str, Any]:
        return {
            **self.stats.as_dict(),
            "flows": {
                "active": len(self.table.active),
                "stored": self.stored,
                "scored": self.scored,
                "not_scored": dict(self.skipped),
                "terminations": dict(self.terminations),
                "evicted": self.table.evicted,
                "flow_limit_reached": self.limit_reached,
            },
            "models": self.models,
            "predictions": self.scorer.summary.as_dict() if self.scorer else None,
            "detections": self.detections,
        }

    def finish(self, reason: str, status: str = "completed", error: str | None = None) -> dict[str, Any]:
        self._collect(self.table.close(reason))
        self.flush()
        self.evaluate_windows(final=True)
        if self.engine is not None:
            self.detections = self.engine.finish(status, error)
        # Covers every flow and its features in order, so two analyses can be compared by one value.
        result = {**self.statistics(), "flows_sha256": self.digest.hexdigest()}
        if self.run_id:
            with session_scope() as session:
                run = session.get(InferenceRun, self.run_id)
                run.status, run.error_message, run.completed_at = status, error, utcnow()
                run.row_count = run.stored_rows = self.scored
                run.summary = self.scorer.summary.as_dict() if self.scorer else {"anomaly_only": True}
        return result


def clear_previous(session: Session, capture: Capture | None = None, monitoring: MonitoringSession | None = None) -> None:
    """Remove the partial output of an interrupted attempt before starting again."""
    if monitoring is not None:
        runs, flows = InferenceRun.session_id == monitoring.id, NetworkFlow.session_id == monitoring.id
        detections, groups, checks = DetectionEvent.session_id == monitoring.id, AlertGroup.session_id == monitoring.id, DetectionRun.session_id == monitoring.id
    else:
        runs = (InferenceRun.capture_id == capture.id) & InferenceRun.session_id.is_(None)
        flows = (NetworkFlow.capture_id == capture.id) & NetworkFlow.session_id.is_(None)
        detections = (DetectionEvent.capture_id == capture.id) & DetectionEvent.session_id.is_(None)
        groups = (AlertGroup.capture_id == capture.id) & AlertGroup.session_id.is_(None)
        checks = (DetectionRun.capture_id == capture.id) & DetectionRun.session_id.is_(None)
        assets.clear_hosts(session, capture.id, None)
    # Alerts that an analyst already worked on stay. Their fingerprints connect them to the new results.
    worked_on = select(Alert.id).join(DetectionEvent, Alert.detection_id == DetectionEvent.id).where(
        detections, or_(Alert.status != "new", Alert.id.in_(select(CaseLink.alert_id).where(CaseLink.alert_id.is_not(None)))))
    if session.scalar(worked_on.limit(1)) is None:
        session.query(DetectionRun).filter(checks).delete(synchronize_session=False)
        session.query(AlertGroup).filter(groups).delete(synchronize_session=False)
    session.query(InferenceRun).filter(runs).delete()
    session.query(NetworkFlow).filter(flows).delete()
