"""Scoring a stored capture or dataset again and comparing the result with an earlier run.

Every analysis adds its own inference run. Earlier runs and predictions are never changed.
"""

import uuid
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import storage
from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.database.session import session_scope
from app.detection.flowframe import context_flows
from app.models import Capture, DatasetVersion, HistoricalAnalysis, InferenceRun, ModelVersion, NetworkFlow, Prediction, StoredFile
from app.services import inference, jobs, registry
from app.services.inference import Scorer

BATCH = 2000
BENIGN = "Benign"


def get(session: Session, analysis_id: uuid.UUID) -> HistoricalAnalysis:
    analysis = session.get(HistoricalAnalysis, analysis_id)
    if analysis is None:
        raise NotFound("Historical analysis", analysis_id)
    return analysis


def start(session: Session, name: str | None, capture_id, dataset_version_id, model_id, baseline_run_id) -> HistoricalAnalysis:
    """Without a model, the model of the baseline run is used again."""
    if (capture_id is None) == (dataset_version_id is None):
        raise AppError("one_source", "Choose either a capture or a dataset version.", 422)
    source = session.get(Capture if capture_id else DatasetVersion, capture_id or dataset_version_id)
    if source is None:
        raise NotFound("Capture" if capture_id else "Dataset version", capture_id or dataset_version_id)
    R = InferenceRun
    if baseline_run_id:
        baseline = session.get(R, baseline_run_id)
        if baseline is None:
            raise NotFound("Inference run", baseline_run_id)
        same = baseline.capture_id == capture_id and baseline.session_id is None if capture_id else baseline.dataset_version_id == dataset_version_id
        if not same:
            raise Conflict("other_source", "The baseline run belongs to another source.")
    else:
        stmt = select(R).where(R.status == "completed")
        stmt = stmt.where(R.capture_id == capture_id, R.session_id.is_(None)) if capture_id else stmt.where(R.dataset_version_id == dataset_version_id)
        baseline = session.scalar(stmt.order_by(R.created_at).limit(1))
        if baseline is None:
            raise Conflict("no_baseline", "This source has no completed predictions to compare with.")
    if baseline.status != "completed":
        raise Conflict("baseline_incomplete", "The baseline run did not complete.")
    if baseline.model.kind == "anomaly":
        raise Conflict("no_classes", "The baseline has anomaly scores only and no classes to compare.")
    model = registry.resolve(session, model_id, "") if model_id else baseline.model
    if model.kind == "anomaly":
        raise AppError("not_a_classifier", "Choose a classifier.", 422)
    if capture_id and model.feature_set != "capture":
        raise AppError("incompatible_model", "Captures cannot provide the features of this model. Choose one with the capture feature set.", 422)
    if dataset_version_id:
        inference.check_schema(session, model, source)
    analysis = HistoricalAnalysis(
        name=name or f"{model.name} v{model.version} on {source.name if capture_id else source.file.original_filename}"[:200],
        capture_id=capture_id, dataset_version_id=dataset_version_id, source_sha256=source.file.sha256, baseline_run_id=baseline.id,
        model_version_id=model.id, feature_schema_id=model.feature_schema_id, preprocessing=model.preprocessing)
    session.add(analysis)
    session.flush()
    analysis.job_id = jobs.enqueue(
        session, "historical_analysis", {"analysis_id": str(analysis.id), **({"capture_id": str(capture_id)} if capture_id else {})},
        None if capture_id else source.dataset_id).id
    session.commit()
    return analysis


def execute(analysis_id: uuid.UUID, job_id: uuid.UUID, progress) -> dict[str, Any]:
    with session_scope() as session:
        analysis = get(session, analysis_id)
        if analysis.run_id:  # output of an interrupted attempt
            session.query(InferenceRun).filter(InferenceRun.id == analysis.run_id).delete()
        run = InferenceRun(source="reanalysis", status="running", model_version_id=analysis.model_version_id, job_id=job_id,
                           capture_id=analysis.capture_id, dataset_version_id=analysis.dataset_version_id)
        session.add(run)
        session.flush()
        analysis.status, analysis.run_id = "running", run.id
        run_id, baseline_id, capture_id = run.id, analysis.baseline_run_id, analysis.capture_id
    _score_capture(run_id, capture_id, progress) if capture_id else inference.run_dataset(run_id, progress)
    progress(None, None, "Comparing")
    old, new = (_flow_results if capture_id else _file_results)(baseline_id), (_flow_results if capture_id else _file_results)(run_id)
    with session_scope() as session:
        before, after = (session.get(InferenceRun, i).model for i in (baseline_id, run_id))
        comparison, changes = compare(old, new, before, after, "flow_id" if capture_id else "row")
    path = storage.area_root("processed") / "comparisons" / f"{analysis_id}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(changes, path, compression="zstd")
    with session_scope() as session:
        analysis = get(session, analysis_id)
        relative = f"comparisons/{analysis_id}.parquet"
        file = session.scalar(select(StoredFile).where(StoredFile.area == "processed", StoredFile.relative_path == relative))
        if file is None:
            file = StoredFile(area="processed", relative_path=relative, original_filename=path.name, format="parquet", size_bytes=0, sha256="")
            session.add(file)
        file.size_bytes, file.sha256 = path.stat().st_size, storage.sha256_file(path)
        session.flush()
        analysis.changes_file_id, analysis.comparison = file.id, comparison
        analysis.status, analysis.completed_at = "completed", utcnow()
    return {"analysis_id": str(analysis_id), "changed": comparison["changed"]}


def _score_capture(run_id, capture_id, progress) -> None:
    """Score the stored flows again. The same flows were eligible in the original analysis."""
    with session_scope() as session:
        scorer = Scorer(session.get(InferenceRun, run_id).model)
        stmt = context_flows(capture_id).where(NetworkFlow.not_scored_reason.is_(None)).with_only_columns(NetworkFlow.id).order_by(NetworkFlow.id)
        ids = list(session.scalars(stmt))
    for start in range(0, len(ids), BATCH):
        part = ids[start : start + BATCH]
        with session_scope() as session:
            rows = session.execute(select(NetworkFlow.id, NetworkFlow.features).where(NetworkFlow.id.in_(part)).order_by(NetworkFlow.id)).all()
            frame = pd.DataFrame([r.features for r in rows], columns=scorer.bundle.features).astype(float)
            proba, _, missing = scorer.score(frame)
            scorer.store(session, run_id, frame, range(start, start + len(rows)), proba, None, missing, [r.id for r in rows])
        progress(start, len(ids), "Scoring flows")
    with session_scope() as session:
        run = session.get(InferenceRun, run_id)
        run.status, run.completed_at, run.row_count, run.stored_rows, run.summary = "completed", utcnow(), len(ids), len(ids), scorer.summary.as_dict()


def _flow_results(run_id) -> pa.Table:
    with session_scope() as session:
        P = Prediction
        rows = session.execute(select(P.flow_id, P.predicted, P.confidence).where(P.run_id == run_id, P.flow_id.is_not(None)).order_by(P.flow_id)).all()
    return pa.table({"key": pa.array([r[0] for r in rows], pa.int64()), "predicted": pa.array([r[1] for r in rows], pa.string()).dictionary_encode(),
                     "confidence": pa.array([r[2] for r in rows], pa.float32())})


def _file_results(run_id) -> pa.Table:
    with session_scope() as session:
        run = session.get(InferenceRun, run_id)
        file = session.get(StoredFile, run.output_file_id) if run.output_file_id else None
        if file is None:
            raise Conflict("no_output", "The result file of a compared run no longer exists.")
        path = storage.resolve(file.area, file.relative_path)
    return pq.read_table(path, columns=["row", "predicted", "confidence"], read_dictionary=["predicted"]).rename_columns(["key", "predicted", "confidence"])


def compare(old: pa.Table, new: pa.Table, before: ModelVersion, after: ModelVersion, key: str) -> tuple[dict[str, Any], pa.Table]:
    """Compare classes directly only when both models use the same classes with the same meaning."""
    same_classes = before.target == after.target and sorted(before.classes) == sorted(after.classes) and before.label_mapping == after.label_mapping
    if len(old) != len(new) or not pc.all(pc.equal(old["key"], new["key"])).as_py():
        common = np.intersect1d(old["key"].to_numpy(), new["key"].to_numpy())
        old, new = (t.filter(pc.is_in(t["key"], pa.array(common))) for t in (old, new))
    names = []
    for table in (old, new):
        # Chunks can carry different dictionaries, so they are unified before codes are compared.
        predicted = table["predicted"].unify_dictionaries().combine_chunks()
        values = predicted.dictionary.to_pylist() if len(table) else []
        names.append((np.array(values, object), predicted.indices.to_numpy() if len(table) else np.array([], int)))
    reduce = (lambda n: n) if same_classes else (lambda n: BENIGN if n == BENIGN else "Attack")
    level = sorted({reduce(n) for values, _ in names for n in values})
    codes = [np.array([level.index(reduce(n)) for n in values], int)[index] if len(index) else np.array([], int) for values, index in names]
    changed = codes[0] != codes[1]
    matrix = np.bincount(codes[0] * len(level) + codes[1], minlength=len(level) ** 2).reshape(len(level), len(level)) if len(level) else np.zeros((0, 0), int)
    confidence = [t["confidence"].to_numpy() for t in (old, new)]
    comparison = {
        "compared_records": len(codes[0]), "changed": int(changed.sum()), "agreement": round(1 - float(changed.mean()), 6) if len(changed) else None,
        "level": "model_classes" if same_classes else "attack_or_benign",
        "transitions": [{"from": level[i], "to": level[j], "records": int(matrix[i, j])} for i in range(len(level)) for j in range(len(level)) if matrix[i, j]],
        "confidence": None, "baseline": _identity(before), "candidate": _identity(after), "same_model": before.id == after.id,
        "same_feature_schema": before.feature_schema_id == after.feature_schema_id, "notes": [],
    }
    if same_classes and len(changed):
        kept = ~changed
        shift = confidence[1][kept].astype(float) - confidence[0][kept]
        comparison["confidence"] = {"records": int(kept.sum()), "mean_change": round(float(shift.mean()), 6) if kept.any() else None,
                                    "largest_change": round(float(np.abs(shift).max()), 6) if kept.any() else None,
                                    "note": "For records with the same class in both runs. Each model has its own calibration."}
    if not same_classes:
        comparison["notes"].append("The models use different classes, so only attack against benign is compared. Confidences are not comparable and left out.")
    if not comparison["same_feature_schema"]:
        comparison["notes"].append("The models read different feature sets of the same records.")
    comparison["notes"].append("Without ground truth, a change shows a different opinion, not an improvement.")
    position = np.flatnonzero(changed)
    table = pa.table({
        key: old["key"].take(pa.array(position)),
        "baseline_predicted": pa.array(names[0][0][names[0][1][position]].tolist() if len(position) else [], pa.string()),
        "baseline_confidence": pa.array(confidence[0][position], pa.float32()),
        "new_predicted": pa.array(names[1][0][names[1][1][position]].tolist() if len(position) else [], pa.string()),
        "new_confidence": pa.array(confidence[1][position], pa.float32()),
    })
    return comparison, table


def _identity(model: ModelVersion) -> dict[str, Any]:
    return {"model_version_id": str(model.id), "name": model.name, "version": model.version, "target": model.target, "classes": model.classes,
            "feature_schema_id": str(model.feature_schema_id), "artifact_sha256": model.artifact.sha256}


def changes_table(session: Session, analysis: HistoricalAnalysis) -> pa.Table:
    file = session.get(StoredFile, analysis.changes_file_id) if analysis.changes_file_id else None
    if file is None:
        raise Conflict("not_finished", "The comparison is not available.", {"status": analysis.status})
    return pq.read_table(storage.resolve(file.area, file.relative_path))
