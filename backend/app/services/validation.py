"""The Validation Lab: labelled dataset rows, replayed captures and rule tests.

Everything here is offline. It reads stored data only and never sends a packet. Results stay in their
own tables and are never counted as operational traffic.
"""

import time
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Union

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.database.session import session_scope
from app.detection import rules
from app.detection.conditions import Condition, evaluate, validate
from app.detection.flowframe import FEATURE, FLOW_FIELDS, context_flows
from app.ml import data, metrics
from app.ml.artifacts import bundles
from app.ml.features import harmonise_padding
from app.models import Capture, DetectionEvent, DetectionFlow, DetectionRun, MonitoringSession, NetworkFlow, Prediction, ValidationResult, ValidationRun
from app.network.compatibility import primary_split
from app.services import jobs, registry
from app.services import rules as rule_service

BENIGN = "Benign"
KEPT = {"false_negative": 500, "false_positive": 500, "true_positive": 100, "true_negative": 100, "unlabelled": 100}


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)


class RowSelection(BaseModel):
    """Labelled rows of CIC-IDS-Collection. Training rows cannot be chosen."""

    model_config = ConfigDict(extra="forbid")
    subset: Literal["validation", "test"] = "validation"
    classes: list[str] | None = Field(None, min_length=1, max_length=50, description="Broad attack classes; null means all")
    labels: list[str] | None = Field(None, min_length=1, max_length=50, description="Detailed labels; narrows the classes further")
    include_benign: bool = Field(True, description="Needed to measure false positives")
    rows_per_label: int = Field(500, ge=1, le=20_000)
    seed: int = Field(7, ge=0, le=2**31 - 1)


class LabelRule(BaseModel):
    """Ground truth that the analyst knows for a capture, for example from a lab protocol."""

    model_config = ConfigDict(extra="forbid")
    match: Condition
    label: str = Field(min_length=1, max_length=100, description="'Benign' or an attack name")


class DatasetValidation(_Config):
    kind: Literal["dataset"]
    model_version_id: uuid.UUID
    selection: RowSelection = RowSelection()


class ReplayValidation(_Config):
    kind: Literal["replay"]
    capture_id: uuid.UUID
    model_version_id: uuid.UUID | None = Field(None, description="A registered capture model; null uses the active one")
    rule_version_ids: list[uuid.UUID] | None = Field(None, max_length=50, description="Null uses all enabled rules")
    labels: list[LabelRule] = Field([], max_length=50, description="The first match decides")
    unlabelled_is_benign: bool = False


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: uuid.UUID | None = None
    version: int | None = Field(None, ge=1, description="Null means the current version")
    definition: dict[str, Any] | None = Field(None, description="An unsaved draft, instead of rule_id")
    name: str | None = Field(None, max_length=100)
    thresholds: list[Annotated[float, Field(gt=0, le=1e15)]] | None = Field(None, min_length=1, max_length=10, description="Values to try for the first window condition")


class FlowSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capture_ids: list[uuid.UUID] = Field([], max_length=50)
    session_ids: list[uuid.UUID] = Field([], max_length=50)
    time_from: datetime | None = None
    time_to: datetime | None = None


class RulesValidation(_Config):
    kind: Literal["rules"]
    candidates: list[Candidate] = Field(min_length=1, max_length=5)
    rows: RowSelection | None = Field(None, description="Test flow rules on labelled dataset rows")
    flows: FlowSelection | None = Field(None, description="Test rules on stored flows")
    labels: list[LabelRule] = Field([], max_length=50)
    unlabelled_is_benign: bool = False


ValidationConfig = Annotated[Union[DatasetValidation, ReplayValidation, RulesValidation], Field(discriminator="kind")]

SUBSET_NOTE = {
    "validation": "The validation rows were used to choose hyperparameters and active models, so results are slightly optimistic.",
    "test": "These are the held-out test rows. Use this result to describe a model, not to choose one. Choosing by repeated tests makes the test rows useless.",
}
ROW_NOTE = "Every label contributes a similar number of rows. Overall precision and accuracy therefore do not describe real traffic, where attacks are rarer."
LAB_NOTE = "CIC-IDS-Collection was recorded in laboratory networks. Detection quality on other networks is unknown."
DELAY_NOTE = "traffic_time_to_detection is capture time from the first packet to the end of the flow or window. A flow can only be scored after it ended."


def get_run(session: Session, run_id: uuid.UUID) -> ValidationRun:
    run = session.get(ValidationRun, run_id)
    if run is None:
        raise NotFound("Validation run", run_id)
    return run


def start(session: Session, config) -> ValidationRun:
    """Check everything that can be checked before queueing, so mistakes are reported at once."""
    run = ValidationRun(name=config.name, kind=config.kind, configuration=config.model_dump(mode="json", by_alias=True))
    if config.kind == "dataset":
        model = registry.resolve(session, config.model_version_id, "flow-classifier")
        run.model_version_id, run.split_id = model.id, model.split_id
        _check_selection(data.load_split_info(session, model.split_id), config.selection)
    elif config.kind == "replay":
        capture = session.get(Capture, config.capture_id)
        if capture is None:
            raise NotFound("Capture", config.capture_id)
        if capture.status != "ready":
            raise Conflict("not_analysed", "The capture must be analysed successfully first.", {"status": capture.status})
        model = registry.resolve(session, config.model_version_id, "capture-classifier")
        if registry.slot_of(model) != "capture-classifier":
            raise AppError("incompatible_model", "Captures need a classifier with the capture feature set.", 422)
        run.capture_id, run.model_version_id = capture.id, model.id
        for version_id in config.rule_version_ids or []:
            from app.models import DetectionRuleVersion

            if session.get(DetectionRuleVersion, version_id) is None:
                raise NotFound("Rule version", version_id)
        rule_service.check_labels([{"match": item.match} for item in config.labels])
    else:
        if (config.rows is None) == (config.flows is None):
            raise AppError("one_selection", "Choose either labelled dataset rows or stored flows.", 422)
        for c in config.candidates:
            if (c.rule_id is None) == (c.definition is None):
                raise AppError("one_rule", "Each candidate needs either a rule_id or a definition.", 422)
        chosen = rule_service.resolve_candidates(session, [c.model_dump() for c in config.candidates])
        rule_service.check_labels([{"match": item.match} for item in config.labels])
        if config.rows is not None:
            run.split_id = primary_split(session)
            info = data.load_split_info(session, run.split_id)
            _check_selection(info, config.rows)
            for c in chosen:
                _check_dataset_rule(c["rule"], info.preprocessor.features)
    session.add(run)
    session.flush()
    run.job_id = jobs.enqueue(session, "validation_run", {"validation_run_id": str(run.id), **({"capture_id": str(run.capture_id)} if run.capture_id else {})}).id
    session.commit()
    return run


def _check_selection(info: data.SplitInfo, selection: RowSelection) -> list[str]:
    """The detailed labels that the selection means."""
    broad = info.mapping("class")
    if unknown := set(selection.classes or []) - set(broad.values()):
        raise AppError("unknown_classes", f"Unknown classes: {sorted(unknown)}.", 422, {"allowed": sorted(set(broad.values()))})
    if unknown := set(selection.labels or []) - set(broad):
        raise AppError("unknown_labels", f"Unknown labels: {sorted(unknown)}.", 422, {"allowed": sorted(broad)})
    chosen = [label for label, name in broad.items() if label != info.benign and (selection.classes is None or name in selection.classes)
              and (selection.labels is None or label in selection.labels)]
    if selection.include_benign:
        chosen.append(info.benign)
    if not chosen:
        raise AppError("empty_selection", "The selection contains no label.", 422)
    return sorted(chosen)


def _load_rows(info: data.SplitInfo, selection: RowSelection, features: list[str]) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    frame, labels, source_rows = data.load_rows(info, selection.subset, features)
    rng, keep = np.random.default_rng(selection.seed), []
    for label in _check_selection(info, selection):
        positions = np.flatnonzero(labels == label)
        keep.append(positions if len(positions) <= selection.rows_per_label else rng.choice(positions, selection.rows_per_label, replace=False))
    keep = np.sort(np.concatenate(keep))
    return frame.iloc[keep].reset_index(drop=True), labels[keep], source_rows[keep]


# ---------------------------------------------------------------- measuring

def rates(attack: np.ndarray, flagged: np.ndarray) -> dict[str, Any]:
    """Attack against benign. Values without a denominator are null, not zero."""
    tp, fp = int((attack & flagged).sum()), int((~attack & flagged).sum())
    fn, tn = int((attack & ~flagged).sum()), int((~attack & ~flagged).sum())
    ratio = lambda a, b: round(a / b, 6) if b else None  # noqa: E731
    return {"records": len(attack), "true_positives": tp, "false_positives": fp, "true_negatives": tn, "false_negatives": fn,
            "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn), "f1": ratio(2 * tp, 2 * tp + fp + fn),
            "false_positive_rate": ratio(fp, fp + tn)}


def per_label(labels: np.ndarray, flagged: np.ndarray) -> list[dict[str, Any]]:
    return [{"label": str(n), "records": int((labels == n).sum()), "flagged": int(flagged[labels == n].sum()),
             "flagged_rate": round(float(flagged[labels == n].mean()), 6), "reliable": bool((labels == n).sum() >= metrics.MIN_RELIABLE_SUPPORT)}
            for n in np.unique(labels)]


def _store(session: Session, run_id, candidate: str, truth, flagged, predicted=None, confidence=None, correct=None, source_rows=None, flow_ids=None, details=None) -> dict[str, int]:
    """Keep mistakes first and a sample of correct results. Returns how many of each outcome exist."""
    known = np.array([t is not None for t in truth])
    attack = np.array([t is not None and t != BENIGN for t in truth])
    outcome = np.where(~known, "unlabelled", np.where(attack, np.where(flagged, "true_positive", "false_negative"),
                                                     np.where(flagged, "false_positive", "true_negative")))
    rows, counts = [], {}
    for name, limit in KEPT.items():
        positions = np.flatnonzero(outcome == name)
        counts[name] = len(positions)
        if name == "unlabelled":  # Only flagged ones are interesting without ground truth.
            positions = positions[flagged[positions]]
        for i in positions[:limit]:
            rows.append({
                "run_id": run_id, "candidate": candidate[:160], "outcome": name, "truth": truth[i], "correct_class": None if correct is None or not known[i] else bool(correct[i]),
                "predicted": (str(predicted[i])[:160] if predicted[i] is not None else None) if predicted is not None else ("match" if flagged[i] else "no match"),
                "confidence": None if confidence is None or confidence[i] is None else float(confidence[i]),
                "source_row": None if source_rows is None else int(source_rows[i]), "flow_id": None if flow_ids is None else int(flow_ids[i]),
                "details": details(i) if details else {},
            })
    for start in range(0, len(rows), 500):
        session.execute(insert(ValidationResult), rows[start : start + 500])
    return counts


def execute(run_id: uuid.UUID, job_id: uuid.UUID, progress) -> dict[str, Any]:
    from pydantic import TypeAdapter

    with session_scope() as session:
        run = get_run(session, run_id)
        run.status, run.started_at = "running", utcnow()
        session.query(ValidationResult).filter(ValidationResult.run_id == run_id).delete()  # output of an interrupted attempt
        config = TypeAdapter(ValidationConfig).validate_python(run.configuration)
    results, limitations, extra = {"dataset": _run_dataset, "replay": _run_replay, "rules": _run_rules}[config.kind](run_id, job_id, config, progress)
    with session_scope() as session:
        run = get_run(session, run_id)
        run.results, run.limitations, run.status, run.completed_at = results, limitations, "completed", utcnow()
        for key, value in extra.items():
            setattr(run, key, value)
    return {"validation_run_id": str(run_id)}


# ---------------------------------------------------------------- A and D: labelled rows

def _run_dataset(run_id, job_id, config: DatasetValidation, progress):
    progress(None, None, "Loading labelled rows")
    with session_scope() as session:
        model = registry.get_model(session, config.model_version_id)
        info, target, label = data.load_split_info(session, model.split_id), model.target, f"{model.name} v{model.version}"
        bundle = bundles.get(model)
    frame, labels, source_rows = _load_rows(info, config.selection, bundle.features)
    attack = labels != info.benign
    seconds, parts = 0.0, []
    for start in range(0, len(frame), 5000):
        begin = time.perf_counter()
        part = frame.iloc[start : start + 5000]
        parts.append(bundle.score(part) if bundle.kind == "anomaly" else bundle.predict_proba(part))
        seconds += time.perf_counter() - begin
        progress(start, len(frame), "Predicting")
    output = np.concatenate(parts)
    classes = confidence = correct = None
    if bundle.kind == "anomaly":
        flagged = output > bundle.threshold
        predicted = np.where(flagged, "unusual", "usual")
        detail = lambda i: {"label": str(labels[i]), "score": float(output[i]), "threshold": float(bundle.threshold)}  # noqa: E731
        truth = [BENIGN if not a else str(n) for a, n in zip(attack, labels)]
    else:
        y, names = data.encode(labels, info.mapping(target))
        top = output.argmax(1)
        benign = info.benign_class(target)
        flagged, predicted, confidence, correct = top != names.index(benign), np.array(names)[top], output.max(1), top == y
        truth = [BENIGN if not a else names[c] for a, c in zip(attack, y)]
        detail = lambda i: {"label": str(labels[i])}  # noqa: E731
        full = metrics.evaluate(y, output, names, benign, labels)
        classes = {k: full[k] for k in ("accuracy", "macro_precision", "macro_recall", "macro_f1", "weighted_f1", "per_class", "confusion_matrix", "low_support", "not_evaluated")}
    progress(None, None, "Storing results")
    with session_scope() as session:
        counts = _store(session, run_id, label, truth, flagged, predicted, confidence, correct, source_rows, details=detail)
    return {
        "evaluation_type": "offline_labelled_dataset",
        "candidates": [{"candidate": label, "model_version_id": str(config.model_version_id), "attack_detection": rates(attack, flagged),
                        "classes": classes, "per_label": per_label(labels, flagged), "outcomes": counts}],
        "selection": {"rows": len(labels), "labels": {str(n): int(c) for n, c in zip(*np.unique(labels, return_counts=True))},
                      "first_source_rows": source_rows[:20].tolist()},
        "latency": {"inference_seconds": round(seconds, 4), "mean_ms_per_record": round(1000 * seconds / len(labels), 5),
                    "note": "Measured in batches of 5,000 rows, without reading and storing."},
        "kept_records": KEPT,
    }, [SUBSET_NOTE[config.selection.subset], ROW_NOTE, LAB_NOTE], {}


# ---------------------------------------------------------------- B: replay

def label_flows(session: Session, frame: pd.DataFrame, labels: list[LabelRule], unlabelled_is_benign: bool) -> list[str | None]:
    """The analyst's label per flow; None means that the truth is unknown."""
    truth = np.full(len(frame), BENIGN if unlabelled_is_benign else None, dtype=object)
    decided = np.zeros(len(frame), bool)
    for item in labels:
        validate(item.match, FLOW_FIELDS)
        true, _ = evaluate(item.match, frame, FLOW_FIELDS)
        truth[true & ~decided] = item.label
        decided |= true
    return truth.tolist()


def _run_replay(run_id, job_id, config: ReplayValidation, progress):
    from app.services import captures

    with session_scope() as session:
        run = get_run(session, run_id)
        model = registry.get_model(session, run.model_version_id)
        model_id, model_label = model.id, f"{model.name} v{model.version}"
        replay = session.get(MonitoringSession, run.session_id) if run.session_id else None
        if replay is None:
            capture = session.get(Capture, config.capture_id)
            replay = MonitoringSession(kind="replay", capture_id=capture.id, job_id=job_id,
                                       settings={"speed": None, "capture_name": capture.name, "validation_run_id": str(run_id)})
            session.add(replay)
            session.flush()
            run.session_id = replay.id
        replay.job_id = job_id
        session_id = replay.id
    begin = time.perf_counter()
    captures.replay(session_id, job_id, progress, model_id=model_id, rule_version_ids=config.rule_version_ids)
    seconds = time.perf_counter() - begin
    progress(None, None, "Evaluating detections")
    with session_scope() as session:
        replay = session.get(MonitoringSession, session_id)
        statistics = replay.statistics
        engine = session.scalar(select(DetectionRun).where(DetectionRun.session_id == session_id).order_by(DetectionRun.created_at.desc()).limit(1))
        if engine is None or engine.status != "completed":
            raise AppError("detection_failed", engine.error_message if engine else "The replay has no detection run.", 500)
        events = session.scalars(select(DetectionEvent).where(DetectionEvent.session_id == session_id).order_by(DetectionEvent.occurred_at, DetectionEvent.id)).all()
        linked: dict[int, set[int]] = {}
        for detection_id, flow_id in session.execute(select(DetectionFlow.detection_id, DetectionFlow.flow_id).join(
                DetectionEvent, DetectionFlow.detection_id == DetectionEvent.id).where(DetectionEvent.session_id == session_id)):
            linked.setdefault(detection_id, set()).add(flow_id)
        fields = list(dict.fromkeys(f for item in config.labels for f in validate(item.match, FLOW_FIELDS)))
        frame = rule_service.load_selection(session, context_flows(None, session_id), fields)
        ids = frame["id"].astype(int).to_numpy()
        truth = label_flows(session, frame, config.labels, config.unlabelled_is_benign)
        known = np.array([t is not None for t in truth], bool)
        attack = np.array([t is not None and t != BENIGN for t in truth], bool)
        scored = {p.flow_id: p for p in session.execute(select(Prediction.flow_id, Prediction.predicted, Prediction.confidence).where(Prediction.flow_id.in_(
                context_flows(None, session_id).with_only_columns(NetworkFlow.id))))}
        sources: dict[str, set[int]] = {}
        for event in events:
            name = {"model": model_label, "anomaly": "anomaly detector"}.get(event.source) or f"{event.source}: {event.detection_type}"
            sources.setdefault(name, set()).update({event.flow_id} if event.flow_id else linked.get(event.id, set()))
        sources.setdefault(model_label, set())
        candidates = []
        for name, flagged_ids in sorted(sources.items()):
            flagged = np.isin(ids, sorted(flagged_ids)) if flagged_ids else np.zeros(len(ids), bool)
            is_model = name == model_label
            usable = known & np.array([int(i) in scored for i in ids], bool) if is_model else known
            item: dict[str, Any] = {"candidate": name, "flagged_flows": int(flagged.sum()),
                                    "attack_detection": rates(attack[usable], flagged[usable]) if usable.any() else None,
                                    "per_label": per_label(np.array(truth, object)[usable].astype(str), flagged[usable]) if usable.any() else []}
            if is_model:
                item["flows_scored"], item["flows_not_scored"] = len(scored), statistics["flows"]["not_scored"]
            item["outcomes"] = _store(
                session, run_id, name, truth, flagged, [scored[int(i)].predicted if int(i) in scored else None for i in ids] if is_model else None,
                [scored[int(i)].confidence if int(i) in scored else None for i in ids] if is_model else None, flow_ids=ids)
            candidates.append(item)
        delays = np.array([(e.ended_at - e.occurred_at).total_seconds() for e in events])
        results = {
            "evaluation_type": "offline_capture_replay", "candidates": candidates, "flows": len(ids), "labelled_flows": int(known.sum()),
            "ground_truth": "given by the analyst" if known.any() else None,
            "detections": engine.summary if engine else None, "detection_run_id": str(engine.id) if engine else None,
            "detection_events": [{"id": e.id, "source": e.source, "title": e.title, "severity": e.severity, "occurred_at": e.occurred_at.isoformat()} for e in events[:200]],
            "latency": {
                "replay_seconds": round(seconds, 4), "packets": statistics["packets"], "packets_per_second": round(statistics["packets"] / seconds, 1) if seconds else None,
                "model_ms_per_flow": (statistics.get("predictions") or {}).get("mean_latency_ms_per_row"),
                "engine_seconds": engine.summary.get("engine_seconds") if engine else None,
                "traffic_time_to_detection": {"median_seconds": round(float(np.median(delays)), 6), "maximum_seconds": round(float(delays.max()), 6)} if len(delays) else None,
            },
            "flows_sha256": statistics.get("flows_sha256"), "kept_records": KEPT,
        }
    limitations = [DELAY_NOTE, "The replay ran as fast as possible, so processing times do not include waiting for traffic."]
    if not known.any():
        limitations.insert(0, "No ground truth was given. The results show what was detected, not whether it is correct.")
    elif not known.all():
        limitations.insert(0, "Flows without a label are left out of precision and recall.")
    if any(len(v) and n.split(":")[0] in ("window_rule", "behaviour", "statistic") for n, v in sources.items()):
        limitations.append("Detections over several flows link at most 200 supporting flows, so their flow-level recall can be too low.")
    return results, [*limitations, LAB_NOTE], {}


# ---------------------------------------------------------------- C: rules

_FROM_FEATURES = {
    "duration_seconds": lambda f: f["Flow Duration"] / 1e6,
    "fwd_packets": lambda f: f["Total Fwd Packets"], "bwd_packets": lambda f: f["Total Backward Packets"],
    "total_packets": lambda f: f["Total Fwd Packets"] + f["Total Backward Packets"],
    "fwd_bytes": lambda f: f["Fwd Packets Length Total"], "bwd_bytes": lambda f: f["Bwd Packets Length Total"],
    "total_bytes": lambda f: f["Fwd Packets Length Total"] + f["Bwd Packets Length Total"],
}


def _check_dataset_rule(rule, features: list[str]) -> None:
    if rule.kind != "flow":
        raise AppError("no_timestamps", "CIC-IDS-Collection has no times or addresses, so window rules cannot be tested on it. Use stored flows.", 422)
    missing = [f for f in rules.fields_used(rule) if f not in _FROM_FEATURES and f.removeprefix(FEATURE) not in features]
    if missing:
        raise AppError("fields_unavailable", "CIC-IDS-Collection does not contain every field of this rule. Use stored flows instead.", 422,
                       {"unavailable": missing, "available": [*_FROM_FEATURES, *(f"{FEATURE}<name of a capture feature>",)]})


def _run_rules(run_id, job_id, config: RulesValidation, progress):
    progress(None, None, "Loading records")
    with session_scope() as session:
        chosen = rule_service.resolve_candidates(session, [c.model_dump() for c in config.candidates])
        fields = list(dict.fromkeys(f for c in chosen for f in rules.fields_used(c["rule"])))
        if config.rows is not None:
            info = data.load_split_info(session, get_run(session, run_id).split_id)
        else:
            fields = list(dict.fromkeys([*fields, *(f for item in config.labels for f in validate(item.match, FLOW_FIELDS))]))
            selection = config.flows
            stmt = rule_service.select_flows(selection.capture_ids, selection.session_ids, selection.time_from, selection.time_to)
            frame = rule_service.load_selection(session, stmt, fields)
            truth = label_flows(session, frame, config.labels, config.unlabelled_is_benign)
    source_rows = flow_ids = labels = None
    if config.rows is not None:
        raw, labels, source_rows = _load_rows(info, config.rows, info.preprocessor.features)
        raw = harmonise_padding(raw)  # The same view of padding that stored flows have.
        frame = pd.DataFrame({f: (_FROM_FEATURES[f](raw) if f in _FROM_FEATURES else raw[f.removeprefix(FEATURE)]).astype(float).replace([np.inf, -np.inf], np.nan) for f in fields})
        frame.insert(0, "id", np.arange(len(frame)))
        frame["started_at"] = pd.Timestamp(0, tz="UTC")
        truth = [BENIGN if n == info.benign else str(n) for n in labels]
        notes = [SUBSET_NOTE[config.rows.subset], ROW_NOTE, LAB_NOTE]
    else:
        flow_ids = frame["id"].astype(int).to_numpy()
        notes = ["No ground truth was given. The results show what the rules match, not whether it is correct."] if all(t is None for t in truth) else []
        notes.append("Each window is reduced to the flows in it: a flow counts as flagged when it belongs to at least one matching window.")
    known = np.array([t is not None for t in truth], bool)
    attack = np.array([t is not None and t != BENIGN for t in truth], bool)
    ids, candidates, involved = frame["id"].astype(int).to_numpy(), [], {}
    with session_scope() as session:
        for number, c in enumerate(chosen):
            progress(number, len(chosen), "Testing rules")
            result = rule_service.apply(c["rule"], frame)
            involved[c["label"]] = result.pop("_ids")
            flagged = np.isin(ids, sorted(involved[c["label"]])) if involved[c["label"]] else np.zeros(len(ids), bool)
            candidates.append({
                "candidate": c["label"], "rule_version_id": str(c["version_id"]) if c["version_id"] else None, "definition": rules.canonical(c["rule"]),
                **({k: v for k, v in result.items() if k not in ("examples", "examples_shown")} if source_rows is not None else result),
                "attack_detection": rates(attack[known], flagged[known]) if known.any() else None,
                "per_label": per_label(np.array(truth, object)[known].astype(str), flagged[known]) if known.any() else [],
                "outcomes": _store(session, run_id, c["label"], truth, flagged, source_rows=source_rows, flow_ids=flow_ids),
            })
    if any(c["undetermined"] for c in candidates):
        notes.append("For some records a needed field was unavailable. They count as not matched and are reported as undetermined.")
    notes.append("These rules are heuristics written by an analyst. A match is not proof of an attack.")
    return {"evaluation_type": "offline_labelled_dataset" if source_rows is not None else "offline_stored_flows", "records": len(frame),
            "candidates": candidates, "comparison": rule_service.compare(involved) if len(involved) > 1 else None, "kept_records": KEPT}, notes, {}
