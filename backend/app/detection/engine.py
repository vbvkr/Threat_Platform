"""The unified detection engine.

One engine instance processes one context: an original capture analysis, a replay or a live session.
Model predictions, anomaly scores, flow rules, window rules and built-in checks each produce their own
detection events. Scores of different sources are never combined.

Everything is idempotent. The fingerprint of a detection covers its detector, context and traffic, but
not database ids or processing time, so a retry updates the same event and never adds a second alert.
"""

import hashlib
import json
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.database.session import session_scope
from app.detection import builtin, flowframe, policy, rules
from app.models import (
    Alert,
    AlertGroup,
    AnomalyResult,
    DetectionEvent,
    DetectionFlow,
    DetectionRule,
    DetectionRun,
    InferenceRun,
    ModelVersion,
    NetworkFlow,
    Prediction,
    RuleExecution,
)

LINKED_FLOWS = 200  # supporting flows linked per detection; evidence always states the full number
BATCH = 500
BENIGN = "Benign"


def _hash(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


def _bulk(session: Session, statement, rows: list[dict]):
    for start in range(0, len(rows), BATCH):
        yield session.execute(statement, rows[start : start + BATCH])


class RuleCounter:
    def __init__(self):
        self.evaluated = self.matches = self.undetermined = 0
        self.seconds = 0.0


class DetectionEngine:
    def __init__(self, origin: str, capture_id: uuid.UUID | None, session_id: uuid.UUID | None,
                 inference_run_id: uuid.UUID | None, rule_version_ids: list[uuid.UUID] | None = None):
        self.origin, self.capture_id, self.session_id = origin, capture_id, session_id
        self.inference_run_id = inference_run_id
        # Replays repeat traffic that was already analysed, so they never create alerts.
        self.creates_alerts = origin != "replay"
        self.context = str(session_id or capture_id)
        self.by_source: Counter[str] = Counter()
        self.by_severity: Counter[str] = Counter()
        self.alerts = 0
        self.seconds = 0.0
        self.dirty_from: datetime | None = None
        self._counted: set[str] = set()
        with session_scope() as session:
            self._load_rules(session, rule_version_ids)
            models = self._load_models(session)
            run = DetectionRun(
                origin=origin, capture_id=capture_id, session_id=session_id, inference_run_id=inference_run_id,
                creates_alerts=self.creates_alerts,
                configuration={
                    "policy_version": policy.POLICY_VERSION, "models": models,
                    "rules": [{"rule_version_id": str(i), "name": n, "version": v} for i, n, v, *_ in (*self.flow_rules, *self.window_rules)],
                    "builtin": [b["name"] + "@" + str(b["version"]) for b in builtin.catalogue()],
                },
            )
            session.add(run)
            session.flush()
            self.run_id = run.id

    def _load_rules(self, session: Session, version_ids) -> None:
        """Rules are read once. Changes during a live session apply to the next session."""
        self.flow_rules, self.window_rules = [], []
        if version_ids is None:
            versions = [r.current for r in session.scalars(
                select(DetectionRule).where(DetectionRule.status == "enabled").order_by(DetectionRule.name))]
        else:
            from app.models import DetectionRuleVersion

            versions = [session.get(DetectionRuleVersion, i) for i in version_ids]
        for version in versions:
            rule = rules.parse(version.definition)
            entry = (version.id, version.rule.name, version.version, version.severity, rule, version.rule_id)
            (self.flow_rules if rule.kind == "flow" else self.window_rules).append(entry)
        self.counters = defaultdict(RuleCounter)
        self.flow_fields = list(dict.fromkeys(f for r in self.flow_rules for f in rules.fields_used(r[4])))
        windows = [r[4] for r in self.window_rules] + [b.rule for b in builtin.BEHAVIOURS]
        self.window_fields = list(dict.fromkeys(["wire_bytes", *(f for r in windows for f in rules.fields_used(r))]))
        self.longest = max(r.window_seconds for r in windows)

    def _load_models(self, session: Session) -> list[dict]:
        run = session.get(InferenceRun, self.inference_run_id) if self.inference_run_id else None
        ids = [i for i in (run.model_version_id, run.anomaly_model_id) if i] if run else []
        models = [session.get(ModelVersion, i) for i in dict.fromkeys(ids)]
        self.model_names = {m.id: f"{m.name} v{m.version}" for m in models}
        return [{"id": str(m.id), "name": m.name, "version": m.version, "kind": m.kind} for m in models]

    # ------------------------------------------------------------ per flow

    def flows(self, session: Session, flow_ids: list[int]) -> None:
        """Model, anomaly and flow-rule detections of newly stored flows."""
        if not flow_ids:
            return
        started = time.perf_counter()
        stmt = select(NetworkFlow).where(NetworkFlow.id.in_(flow_ids))
        frame = pd.concat(flowframe.load(session, stmt, self.flow_fields))
        earliest = frame["started_at"].min().to_pydatetime()
        self.dirty_from = min(self.dirty_from or earliest, earliest)
        rows = {int(r["id"]): r for _, r in frame.iterrows()} if len(frame) else {}
        events = [*self._model_events(session, flow_ids, rows), *self._anomaly_events(session, flow_ids, rows)]
        for version_id, name, number, severity, rule, rule_id in self.flow_rules:
            begin = time.perf_counter()
            true, unknown = rules.match_flows(rule, frame)
            counter = self.counters[version_id]
            counter.evaluated += len(frame)
            counter.matches += int(true.sum())
            counter.undetermined += int(unknown.sum())
            for _, row in frame[true].iterrows():
                events.append(self._event(
                    "flow_rule", name, f"{name}: {_path(row)}", severity, f"Chosen in version {number} of the rule.", row,
                    key=[str(version_id)], rule_version_id=version_id, group=str(rule_id),
                    evidence={"rule": name, "rule_version": number, "matched_values": rules.flow_evidence(rule, row)},
                ))
            counter.seconds += time.perf_counter() - begin
        self._record(session, events)
        self.seconds += time.perf_counter() - started

    def _model_events(self, session: Session, flow_ids, rows) -> list[dict]:
        if not self.inference_run_id:
            return []
        stmt = select(Prediction.id, Prediction.flow_id, Prediction.predicted, Prediction.confidence, Prediction.probabilities,
                      Prediction.model_version_id, Prediction.imputed_features).where(
            Prediction.run_id == self.inference_run_id, Prediction.flow_id.in_(flow_ids), Prediction.predicted != BENIGN)
        events = []
        for p in session.execute(stmt):
            severity, basis = policy.model_severity(p.predicted, p.confidence)
            events.append(self._event(
                "model", p.predicted, f"Model predicts {p.predicted}: {_path(rows[p.flow_id])}", severity, basis, rows[p.flow_id],
                key=[str(p.model_version_id)], model_version_id=p.model_version_id, prediction_id=p.id, confidence=p.confidence,
                evidence={"model": self.model_names[p.model_version_id], "predicted": p.predicted, "probabilities": p.probabilities,
                          "imputed_features": p.imputed_features},
            ))
        return events

    def _anomaly_events(self, session: Session, flow_ids, rows) -> list[dict]:
        if not self.inference_run_id:
            return []
        stmt = select(AnomalyResult).where(
            AnomalyResult.run_id == self.inference_run_id, AnomalyResult.flow_id.in_(flow_ids), AnomalyResult.is_anomaly)
        return [
            self._event(
                "anomaly", "unusual-flow", f"Unusual flow: {_path(rows[a.flow_id])}", policy.ANOMALY_SEVERITY,
                "Unusual traffic is always rated low, because it is not necessarily malicious.", rows[a.flow_id],
                key=[str(a.detector_id)], model_version_id=a.detector_id, anomaly_id=a.id, score=a.score, threshold=a.threshold,
                evidence={"detector": self.model_names[a.detector_id], "observations": a.observations[:5]},
            )
            for a in session.scalars(stmt)
        ]

    # ------------------------------------------------------------ over time

    def windows(self, session: Session, final: bool = False) -> None:
        """Evaluate every window that new flows can have changed. `final` adds checks over the whole context."""
        if self.dirty_from is None and not final:
            return
        started = time.perf_counter()
        stmt = flowframe.context_flows(self.capture_id, self.session_id)
        if not final and self.dirty_from is not None:
            stmt = stmt.where(NetworkFlow.started_at >= self.dirty_from - timedelta(seconds=self.longest))
        parts = list(flowframe.load(session, stmt, self.window_fields))
        self.dirty_from = None
        if parts:
            frame, events = pd.concat(parts, ignore_index=True), []
            for version_id, name, number, severity, rule, rule_id in self.window_rules:
                begin = time.perf_counter()
                matches, unknown = rules.match_windows(rule, frame)
                events += [self._window_event("window_rule", name, name, severity, f"Chosen in version {number} of the rule.", m,
                                              [str(version_id)], group=str(rule_id), rule_version_id=version_id,
                                              extra={"rule": name, "rule_version": number}) for m in matches]
                if final:  # Only the last pass covers all flows exactly once.
                    counter = self.counters[version_id]
                    counter.evaluated, counter.matches, counter.undetermined = len(frame), len(matches), unknown
                self.counters[version_id].seconds += time.perf_counter() - begin
            events += [self._builtin_event("behaviour", b, m) for b, m in builtin.window_matches(frame)]
            if final:
                events += [self._builtin_event("behaviour", builtin.REGULAR, m) for m in builtin.regular_contacts(frame)]
                events += [self._builtin_event("statistic", builtin.VOLUME, m) for m in builtin.volume_peaks(frame)]
            self._record(session, events)
        self.seconds += time.perf_counter() - started

    def _builtin_event(self, source: str, check: builtin.Behaviour, match: dict) -> dict:
        return self._window_event(source, check.name, check.title, check.severity, f"Fixed for the built-in check {check.key}.", match,
                                  [check.key], builtin=check.key, extra={"check": check.key, "description": check.description})

    def _window_event(self, source, kind, title, severity, basis, match, key, group=None, extra=None, **references) -> dict:
        members = match["group"]
        host = members.get("host")
        row = {
            "src_ip": members.get("src_ip") or host, "dst_ip": members.get("dst_ip"), "dst_port": members.get("dst_port"),
            "protocol": members.get("protocol"), "started_at": match["first"], "ended_at": match["last"], "id": None,
        }
        words = {"src_ip": "from", "dst_ip": "to", "dst_port": "port", "src_port": "source port", "protocol": "over"}
        shown = " ".join(f"{words.get(k, k)} {members[k]}" for k in sorted(members, key=lambda k: ([*words, k].index(k))))
        evidence = {**(extra or {}), "group": members, "flows": match["flows"], "flows_linked": min(match["flows"], LINKED_FLOWS),
                    "measured": match["measured"]}
        if "window_start" in match:
            evidence |= {"window_start": datetime.fromtimestamp(match["window_start"], timezone.utc).isoformat(),
                         "window_seconds": match["window_seconds"]}
        event = self._event(source, kind, f"{title}: {shown}" if shown else title, severity, basis, row,
                            key=[*key, members, match.get("window_start")], evidence=evidence, group=group,
                            score=match["measured"][0]["value"], threshold=match["measured"][0]["threshold"], **references)
        event["_flows"] = match["flow_ids"][:LINKED_FLOWS]
        return event

    # ------------------------------------------------------------ storing

    def _event(self, source, kind, title, severity, basis, row, key, evidence, group=None, **references) -> dict:
        flow_id = None if row["id"] is None else int(row["id"])
        # A flow is identified by its endpoints and start, which are equal after a retry. A window is identified by its key alone.
        traffic = None if flow_id is None else [row[k] for k in ("src_ip", "dst_ip", "src_port", "dst_port", "protocol", "started_at")]
        none = dict.fromkeys(("confidence", "score", "threshold", "model_version_id", "rule_version_id", "builtin", "prediction_id", "anomaly_id"))
        return {
            **none, **references,
            "fingerprint": _hash(source, kind, key, self.context, traffic),
            "run_id": self.run_id, "source": source, "detection_type": kind[:120], "title": title[:300], "severity": severity,
            "severity_basis": basis, "origin": self.origin, "capture_id": self.capture_id, "session_id": self.session_id,
            "flow_id": flow_id, "src_ip": _none(row["src_ip"]), "dst_ip": _none(row["dst_ip"]),
            "dst_port": None if _none(row["dst_port"]) is None else int(row["dst_port"]), "protocol": _none(row["protocol"]),
            "occurred_at": row["started_at"].to_pydatetime(), "ended_at": row["ended_at"].to_pydatetime(), "evidence": evidence,
            "created_at": utcnow(), "_flows": [], "_key": _hash(self.context, source, group or kind, _none(row["src_ip"]), _none(row["dst_ip"])),
        }

    def _record(self, session: Session, events: list[dict]) -> None:
        if not events:
            return
        # One statement cannot update a row twice, so equal fingerprints are reduced first.
        events = list({e["fingerprint"]: e for e in events}.values())
        session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"detections:{self.context}"))))
        statement = insert(DetectionEvent)
        changing = ("run_id", "flow_id", "prediction_id", "anomaly_id", "evidence", "score", "ended_at", "occurred_at")
        statement = statement.on_conflict_do_update(
            index_elements=["fingerprint"], set_={c: statement.excluded[c] for c in changing}
        ).returning(DetectionEvent.id, DetectionEvent.fingerprint)
        rows = [{k: v for k, v in e.items() if not k.startswith("_")} for e in events]
        ids = {fingerprint: i for result in _bulk(session, statement, rows) for i, fingerprint in result}
        links = [{"detection_id": ids[e["fingerprint"]], "flow_id": f} for e in events for f in e["_flows"]]
        for _ in _bulk(session, insert(DetectionFlow).on_conflict_do_nothing(), links):
            pass
        for event in events:
            if event["fingerprint"] not in self._counted:
                self._counted.add(event["fingerprint"])
                self.by_source[event["source"]] += 1
                self.by_severity[event["severity"]] += 1
        if self.creates_alerts:
            self._create_alerts(session, [(ids[e["fingerprint"]], e) for e in events if policy.creates_alert(e["severity"])])

    def _create_alerts(self, session: Session, pairs: list[tuple[int, dict]]) -> None:
        known: set[int] = set()
        for start in range(0, len(pairs), 5000):
            known |= set(session.scalars(select(Alert.detection_id).where(Alert.detection_id.in_([i for i, _ in pairs[start : start + 5000]]))))
        pairs = sorted((p for p in pairs if p[0] not in known), key=lambda p: (p[1]["occurred_at"], p[0]))
        if not pairs:
            return
        groups = self._groups(session, {e["_key"] for _, e in pairs})
        gap, alerts, changed, created = timedelta(seconds=policy.GROUP_GAP_SECONDS), [], {}, []
        for detection_id, event in pairs:
            moment, candidates = event["occurred_at"], groups[event["_key"]]
            group = next((g for g in reversed(candidates) if g["first_occurrence"] - gap <= moment <= g["last_occurrence"] + gap), None)
            if group is None:
                group = {
                    "id": uuid.uuid4(), "correlation_key": event["_key"], "title": _group_title(event), "source": event["source"],
                    "detection_type": event["detection_type"], "severity": event["severity"], "capture_id": self.capture_id,
                    "session_id": self.session_id, "src_ip": event["src_ip"], "dst_ip": event["dst_ip"],
                    "first_occurrence": moment, "last_occurrence": moment, "alert_count": 0, "created_at": utcnow(),
                }
                candidates.append(group)
                created.append(group)
            else:
                changed[group["id"]] = group
            group["first_occurrence"], group["last_occurrence"] = min(group["first_occurrence"], moment), max(group["last_occurrence"], moment)
            group["severity"] = policy.highest(group["severity"], event["severity"])
            group["alert_count"] += 1
            now = utcnow()
            alerts.append({
                "id": uuid.uuid4(), "detection_id": detection_id, "group_id": group["id"], "title": event["title"],
                "description": _describe(event), "severity": event["severity"], "status": "new", "occurred_at": moment,
                "created_at": now, "updated_at": now,
            })
        fresh = {g["id"] for g in created}
        for _ in _bulk(session, insert(AlertGroup), created):
            pass
        for _ in _bulk(session, insert(Alert), alerts):
            pass
        for group in changed.values():
            if group["id"] not in fresh:
                values = {k: group[k] for k in ("first_occurrence", "last_occurrence", "severity", "alert_count")}
                session.execute(update(AlertGroup).where(AlertGroup.id == group["id"]).values(**values))
        self.alerts += len(alerts)

    @staticmethod
    def _groups(session: Session, keys: set[str]) -> dict[str, list[dict]]:
        found: dict[str, list[dict]] = {k: [] for k in keys}
        ordered = sorted(keys)
        for start in range(0, len(ordered), 5000):
            stmt = select(AlertGroup).where(AlertGroup.correlation_key.in_(ordered[start : start + 5000])).order_by(AlertGroup.last_occurrence)
            for g in session.scalars(stmt):
                found[g.correlation_key].append({c: getattr(g, c) for c in ("id", "first_occurrence", "last_occurrence", "severity", "alert_count")})
        return found

    def summary(self) -> dict[str, Any]:
        return {"detections": dict(self.by_source), "severities": dict(self.by_severity), "new_alerts": self.alerts,
                "engine_seconds": round(self.seconds, 4)}

    def finish(self, status: str = "completed", error: str | None = None) -> dict[str, Any]:
        with session_scope() as session:
            run = session.get(DetectionRun, self.run_id)
            if run is None:
                return self.summary()
            run.status, run.error_message, run.completed_at, run.summary = status, error, utcnow(), self.summary()
            for version_id, *_ in (*self.flow_rules, *self.window_rules):
                c = self.counters[version_id]
                session.add(RuleExecution(run_id=run.id, rule_version_id=version_id, flows_evaluated=c.evaluated, matches=c.matches,
                                          undetermined=c.undetermined, seconds=round(c.seconds, 4)))
        return self.summary()


def _none(value):
    return None if value is None or pd.isna(value) else value


def _path(row) -> str:
    port = _none(row["dst_port"])
    return f"{row['src_ip']} to {row['dst_ip']}" + (f" port {int(port)}" if port is not None else "") + f" ({row['protocol']})"


def _group_title(event: dict) -> str:
    ends = " to ".join(str(v) for v in (event["src_ip"], event["dst_ip"]) if v)
    kind = {"model": f"Model predicts {event['detection_type']}", "anomaly": "Unusual flows"}.get(event["source"], event["detection_type"])
    return f"{kind}: {ends}"[:300] if ends else kind


def _describe(event: dict) -> str:
    return {
        "model": "A classifier assigned this flow to an attack class. This is a prediction, not a confirmed attack.",
        "anomaly": "The flow differs from the benign reference traffic. Unusual traffic is not necessarily malicious.",
        "flow_rule": "The flow meets every condition of a detection rule.",
        "window_rule": "The flows in this time window reach the limits of a detection rule.",
        "behaviour": "A built-in heuristic noticed this behaviour. Normal software can cause it too.",
    }[event["source"]] + " " + event["severity_basis"]



def reprocess(capture_id, session_id, progress) -> dict[str, Any]:
    """Run the current rules over stored flows again, with the predictions that were made at the time."""
    with session_scope() as session:
        stmt = select(InferenceRun).where(InferenceRun.source.in_(("capture", "live", "replay")))
        if session_id:
            stmt, origin = stmt.where(InferenceRun.session_id == session_id), None
        else:
            stmt, origin = stmt.where(InferenceRun.capture_id == capture_id, InferenceRun.session_id.is_(None)), "capture"
        run = session.scalar(stmt.order_by(InferenceRun.created_at.desc()).limit(1))
        if origin is None:
            from app.models import MonitoringSession

            origin = session.get(MonitoringSession, session_id).kind
        run_id = run.id if run else None
        ids = list(session.scalars(flowframe.context_flows(capture_id, session_id).with_only_columns(NetworkFlow.id).order_by(NetworkFlow.id)))
    engine = DetectionEngine(origin, capture_id, session_id, run_id)
    try:
        for start in range(0, len(ids), BATCH):
            with session_scope() as session:
                engine.flows(session, ids[start : start + BATCH])
            progress(start, len(ids), "Evaluating flows")
        progress(None, None, "Evaluating time windows")
        with session_scope() as session:
            engine.windows(session, final=True)
    except BaseException as exc:
        engine.finish("cancelled" if type(exc).__name__ == "JobCancelled" else "failed", type(exc).__name__)
        raise
    return {"detection_run_id": str(engine.run_id), **engine.finish()}
