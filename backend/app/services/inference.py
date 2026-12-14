"""Predictions on single records, batches and stored datasets. Nothing here trains a model."""

import math
import os
import stat
import time
import uuid
from collections import Counter
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy.orm import Session

from app.core import storage
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.data.fingerprint import fingerprint
from app.database.base import utcnow
from app.database.session import session_scope
from app.ml import anomaly, data, metrics
from app.ml.artifacts import bundles
from app.models import AnomalyResult, DatasetVersion, InferenceRun, ModelEvaluation, ModelVersion, Prediction, StoredFile
from app.services import datasets, jobs, registry
from app.services.schema_registry import check_compatibility

Progress = Callable[[int | None, int | None, str], None]
CONFIDENCE_BINS = 20
MAX_SYNC_ROWS = 1000


def plain(value: Any) -> float | None:
    """JSON has no NaN or infinity; both count as missing for the models."""
    value = float(value)
    return value if math.isfinite(value) else None


class RunSummary:
    """Totals over every row of a run, including rows that are not stored in the database."""

    def __init__(self, classes: list[str]):
        self.classes, self.counts = classes, np.zeros(len(classes), np.int64)
        self.histogram = np.zeros(CONFIDENCE_BINS, np.int64)
        self.imputed: Counter[str] = Counter()
        self.rows, self.seconds, self.anomalies, self.anomaly_rows = 0, 0.0, 0, 0

    def add(self, proba: np.ndarray, missing: pd.DataFrame, seconds: float) -> None:
        self.counts += np.bincount(proba.argmax(1), minlength=len(self.classes))
        self.histogram += np.histogram(proba.max(1), CONFIDENCE_BINS, (0, 1))[0]
        self.imputed.update({n: int(c) for n, c in missing.sum().items() if c})
        self.rows += len(proba)
        self.seconds += seconds

    def as_dict(self) -> dict[str, Any]:
        return {
            "predicted_classes": dict(zip(self.classes, self.counts.tolist())),
            "confidence_histogram": {"edges": np.linspace(0, 1, CONFIDENCE_BINS + 1).round(2).tolist(),
                                     "counts": self.histogram.tolist()},
            "imputed_values": dict(self.imputed),
            "inference_seconds": round(self.seconds, 4),
            "mean_latency_ms_per_row": round(1000 * self.seconds / self.rows, 5) if self.rows else None,
            "anomalies": {"scored": self.anomaly_rows, "flagged": self.anomalies} if self.anomaly_rows else None,
        }


class Scorer:
    """A classifier, optionally with a separate anomaly detector, applied to batches of raw rows."""

    def __init__(self, model: ModelVersion, detector: ModelVersion | None = None):
        self.model_id, self.bundle = model.id, bundles.get(model)
        self.detector_id = detector.id if detector else None
        self.detector = bundles.get(detector) if detector else None
        self.summary = RunSummary(self.bundle.classes)

    def score(self, frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray | None, pd.DataFrame]:
        """Return (probabilities, anomaly scores, mask of values the pipeline had to impute)."""
        missing = self.bundle.pipeline.clean(frame).isna()
        start = time.perf_counter()
        proba = self.bundle.predict_proba(frame)
        self.summary.add(proba, missing, time.perf_counter() - start)
        scores = None
        if self.detector:
            scores = self.detector.score(frame)
            self.summary.anomaly_rows += len(scores)
            self.summary.anomalies += int((scores > self.detector.threshold).sum())
        return proba, scores, missing

    def store(self, session: Session, run_id: uuid.UUID, frame: pd.DataFrame, rows, proba, scores, missing,
              flow_ids=None) -> list[Prediction]:
        predictions = []
        for i, row in enumerate(rows):
            top = int(proba[i].argmax())
            predictions.append(Prediction(
                run_id=run_id, model_version_id=self.model_id, row=int(row), flow_id=flow_ids[i] if flow_ids else None,
                predicted=self.bundle.classes[top], confidence=min(1.0, float(proba[i][top])),
                probabilities={c: round(float(p), 6) for c, p in zip(self.bundle.classes, proba[i])},
                features={n: plain(v) for n, v in zip(self.bundle.features, frame[self.bundle.features].iloc[i])},
                imputed_features=[n for n, m in zip(missing.columns, missing.iloc[i]) if m],
            ))
        session.add_all(predictions)
        session.flush()
        if scores is not None:
            store_anomalies(session, run_id, self.detector, self.detector_id, frame, rows, scores, flow_ids, predictions)
        return predictions


def store_anomalies(session: Session, run_id, detector, detector_id, frame, rows, scores, flow_ids=None, predictions=None) -> None:
    cleaned = detector.pipeline.clean(frame)
    for i, row in enumerate(rows):
        session.add(AnomalyResult(
            detector_id=detector_id, run_id=run_id, row=int(row), score=float(scores[i]), threshold=detector.threshold,
            prediction_id=predictions[i].id if predictions else None, flow_id=flow_ids[i] if flow_ids else None,
            is_anomaly=bool(scores[i] > detector.threshold),
            features={n: plain(v) for n, v in cleaned.iloc[i].items()},
            observations=anomaly.observations(detector, cleaned.iloc[i]),
        ))
    session.flush()


def resolve_models(session: Session, model_id, use_anomaly: bool) -> tuple[ModelVersion, ModelVersion | None]:
    model = registry.resolve(session, model_id, "flow-classifier")
    if model.kind == "anomaly":
        raise AppError("not_a_classifier", "Choose a classifier. Anomaly detectors run alongside it.", 422)
    detector = None
    if use_anomaly:
        detector = registry.active_model(session, registry.slot_of(model).replace("classifier", "anomaly"))
        if detector is None:
            raise Conflict("no_active_detector", "No anomaly detector is active for this feature set.")
    return model, detector


def records_frame(records: list[dict[str, Any]], features: list[str]) -> pd.DataFrame:
    """Build rows from JSON. A missing name is an error; a null value is imputed and reported."""
    for number, record in enumerate(records):
        missing = [n for n in features if n not in record]
        if missing:
            raise AppError("missing_features", f"Record {number} lacks {len(missing)} required features.", 422,
                           {"record": number, "missing": missing})
        wrong = [n for n in features if record[n] is not None and (isinstance(record[n], bool) or not isinstance(record[n], (int, float)))]
        if wrong:
            raise AppError("not_numeric", f"Record {number} has values that are not numbers.", 422, {"record": number, "features": wrong})
        if all(record[n] is None for n in features):
            raise AppError("no_values", f"Record {number} has no values.", 422, {"record": number})
    # The schema decides the column order, whatever order the client used.
    return pd.DataFrame([[record[n] for n in features] for record in records], columns=features, dtype=np.float64)


def predict_records(session: Session, records: list[dict], model_id, use_anomaly: bool, source: str) -> InferenceRun:
    model, detector = resolve_models(session, model_id, use_anomaly)
    scorer = Scorer(model, detector)
    frame = records_frame(records, scorer.bundle.features)
    proba, scores, missing = scorer.score(frame)
    run = InferenceRun(
        source=source, status="completed", model_version_id=model.id, anomaly_model_id=scorer.detector_id,
        row_count=len(frame), stored_rows=len(frame), summary=scorer.summary.as_dict(), completed_at=utcnow(),
    )
    session.add(run)
    session.flush()
    scorer.store(session, run.id, frame, range(len(frame)), proba, scores, missing)
    session.commit()
    return run


def start_dataset_run(session: Session, dataset_id, version_number, model_id, use_anomaly, label_column) -> InferenceRun:
    version = datasets.get_version(session, dataset_id, version_number)
    if version.status != "ready":
        raise Conflict("not_profiled", "The dataset must finish profiling first.", {"status": version.status, "reason": version.status_message})
    model, detector = resolve_models(session, model_id, use_anomaly)
    check_schema(session, model, version)
    names = {c["name"]: c["type"] for c in version.columns}
    if label_column is not None and label_column not in names:
        raise AppError("unknown_columns", f"The dataset has no column '{label_column}'.", 422)
    run = InferenceRun(
        source="dataset", model_version_id=model.id, anomaly_model_id=detector.id if detector else None,
        dataset_version_id=version.id, summary={"label_column": label_column},
    )
    session.add(run)
    session.flush()
    run.job_id = jobs.enqueue(session, "inference_dataset", {"inference_run_id": str(run.id)}, version.dataset_id).id
    session.commit()
    return run


def check_schema(session: Session, model: ModelVersion, version: DatasetVersion) -> dict:
    from app.models import FeatureSchema

    profile = datasets.latest_profile(session, version)
    report = check_compatibility(session.get(FeatureSchema, model.feature_schema_id), version.columns, profile.profile if profile else None)
    if not report["compatible"]:
        raise AppError("incompatible_schema", "The dataset does not provide the features this model needs.", 422,
                       {"missing_columns": report["missing_columns"], "errors": report["errors"]})
    return report


def find_label_column(columns: list[dict], target: str, config) -> str | None:
    """Prefer detailed labels, because every target can be derived from them."""
    names = {c["name"] for c in columns}
    if target == "label":  # Broad classes cannot verify a detailed prediction.
        return config.label_column if config.label_column in names else None
    return next((n for n in (config.label_column, config.class_column) if n and n in names), None)


def encode_truth(values: np.ndarray, mapping: dict[str, str], classes: list[str], broad: dict[str, str]) -> tuple[np.ndarray, dict[str, int]]:
    """Map provided labels to model classes; -1 marks labels the model does not know."""
    known = {c.casefold(): i for i, c in enumerate(classes)}
    known |= {label.casefold(): classes.index(c) for label, c in mapping.items()}
    if set(classes) == set(data.BINARY):
        known |= {broad[label].casefold(): classes.index(c) for label, c in mapping.items()}
    unique, index = np.unique(values.astype(str), return_inverse=True)
    codes = np.array([known.get(u.strip().casefold(), -1) for u in unique])
    encoded = codes[index]
    unknown = {str(u): int((index == i).sum()) for i, u in enumerate(unique) if codes[i] < 0}
    return encoded, unknown


def row_hashes(frame: pd.DataFrame) -> np.ndarray:
    # 32-bit values, so a CSV round trip does not hide an identical row.
    return fingerprint([pa.array(frame[n].to_numpy(np.float32), from_pandas=False) for n in frame.columns])


def run_dataset(run_id: uuid.UUID, progress: Progress) -> dict[str, Any]:
    """Job body: score a stored file in batches and write all results to Parquet."""
    with session_scope() as session:
        run = session.get(InferenceRun, run_id)
        if run is None:
            raise NotFound("Inference run", run_id)
        session.query(Prediction).filter(Prediction.run_id == run_id).delete()
        session.query(AnomalyResult).filter(AnomalyResult.run_id == run_id).delete()
        run.status = "running"
        version = session.get(DatasetVersion, run.dataset_version_id)
        model = registry.get_model(session, run.model_version_id)
        detector = registry.get_model(session, run.anomaly_model_id) if run.anomaly_model_id else None
        check_schema(session, model, version)
        source, total, columns = datasets.version_source(version), version.row_count, version.columns
        kind = version.dataset.kind
        info = data.load_split_info(session, model.split_id)
        mapping, model_id, target, label_column = model.label_mapping, model.id, model.target, run.summary.get("label_column")
        scorer = Scorer(model, detector)

    bundle, limit = scorer.bundle, get_settings().stored_predictions_per_run
    label_column = label_column or find_label_column(columns, target, info.config)
    folder = storage.area_root("processed") / "inference"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{run_id}.parquet"
    if path.exists():
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    fields = [("row", pa.int64()), ("predicted", pa.string()), ("confidence", pa.float32())]
    fields += [(f"p_{c}", pa.float32()) for c in bundle.classes]
    fields += [("anomaly_score", pa.float32()), ("is_anomaly", pa.bool_())] if detector else []
    schema, offset, stored = pa.schema(fields), 0, 0
    truth, probabilities, labels, hashes = [], [], [], []
    wanted = [*dict.fromkeys([*bundle.features, *(scorer.detector.features if detector else [])])]
    writer = pq.ParquetWriter(path, schema, compression="zstd")
    try:
        for batch in source.batches([*wanted, *([label_column] if label_column else [])]):
            frame = batch.select(wanted).to_pandas().astype(np.float64)
            proba, scores, missing = scorer.score(frame)
            rows = np.arange(offset, offset + len(frame))
            values = [rows, np.array(bundle.classes)[proba.argmax(1)], proba.max(1).astype(np.float32), *proba.astype(np.float32).T]
            if detector:
                values += [scores.astype(np.float32), scores > scorer.detector.threshold]
            writer.write_table(pa.table([pa.array(v, t) for v, (_, t) in zip(values, fields)], schema=schema))
            if stored < limit:
                part = slice(0, limit - stored)
                with session_scope() as session:
                    scorer.store(session, run_id, frame[part], rows[part], proba[part], scores[part] if detector else None, missing[part])
                stored += len(rows[part])
            if label_column:
                probabilities.append(proba.astype(np.float32))
                labels.append(np.asarray(batch.column(label_column).cast(pa.string()).fill_null("").to_pylist(), dtype=str))
                hashes.append(row_hashes(bundle.pipeline.clean(frame)))
            offset += len(frame)
            progress(offset, total, "Predicting")
    finally:
        writer.close()
    os.chmod(path, stat.S_IREAD)

    summary = {"label_column": label_column, **scorer.summary.as_dict(), "evaluation": None}
    evaluation = None
    if label_column:
        progress(None, None, "Evaluating against the provided labels")
        names, proba = np.concatenate(labels), np.concatenate(probabilities).astype(np.float64)
        truth, unknown = encode_truth(names, mapping, bundle.classes, info.mapping("class"))
        usable = truth >= 0
        overlap = training_overlap(info, bundle, np.concatenate(hashes))
        independent = kind != "primary" and overlap["train"] == 0
        summary["evaluation"] = {
            "rows_with_known_labels": int(usable.sum()), "unknown_labels": dict(list(unknown.items())[:50]), "overlap": overlap,
            "independence": "external_labelled" if independent else "demonstration",
            "note": "No row equals a training row. Similar or related traffic is still possible." if independent else
            "Part of this data belongs to the training dataset. These results demonstrate the model and are not an independent evaluation.",
        }
        if usable.any():
            metrics_ = metrics.evaluate(truth[usable], proba[usable], bundle.classes, info.benign_class(target), names[usable])
            evaluation = ModelEvaluation(model_version_id=model_id, subset="dataset", independence=summary["evaluation"]["independence"],
                                         metrics={**metrics_, "overlap": overlap})

    with session_scope() as session:
        run = session.get(InferenceRun, run_id)
        file = StoredFile(area="processed", relative_path=f"inference/{run_id}.parquet", original_filename=path.name,
                          format="parquet", size_bytes=path.stat().st_size, sha256=storage.sha256_file(path))
        session.add(file)
        if evaluation:
            evaluation.dataset_version_id = run.dataset_version_id
            session.add(evaluation)
        session.flush()
        if evaluation:
            summary["evaluation"]["evaluation_id"] = str(evaluation.id)
        run.output_file_id, run.row_count, run.stored_rows, run.summary = file.id, offset, stored, summary
        run.status, run.completed_at = "completed", utcnow()
    return {"inference_run_id": str(run_id), "rows": offset}


def training_overlap(info: data.SplitInfo, bundle, hashes: np.ndarray) -> dict[str, int]:
    """Rows whose model inputs are identical to a row of each split part."""
    result = {"rows": len(hashes)}
    for split in ("train", "validation", "test"):
        frame, _, _ = data.load_rows(info, split, bundle.features)
        result[split] = int(np.isin(hashes, row_hashes(bundle.pipeline.clean(frame))).sum())
    return result


def store_row(session: Session, run: InferenceRun, row: int) -> Prediction:
    """Save one row of a file run as a prediction record, so that it can be explained."""
    from sqlalchemy import select

    if existing := session.scalar(select(Prediction).where(Prediction.run_id == run.id, Prediction.row == row)):
        return existing
    if run.dataset_version_id is None or run.status != "completed" or not 0 <= row < run.row_count:
        raise NotFound("Row", row)
    scorer = Scorer(registry.get_model(session, run.model_version_id))
    position, source = 0, datasets.version_source(session.get(DatasetVersion, run.dataset_version_id))
    for batch in source.batches(scorer.bundle.features):
        if row < position + batch.num_rows:
            frame = batch.slice(row - position, 1).to_pandas().astype(np.float64)
            proba, _, missing = scorer.score(frame)
            prediction = scorer.store(session, run.id, frame, [row], proba, None, missing)[0]
            run.stored_rows += 1
            session.commit()
            return prediction
        position += batch.num_rows
    raise NotFound("Row", row)


def read_rows(session: Session, run: InferenceRun, offset: int, limit: int, predicted: str | None) -> dict[str, Any]:
    """A page of all results of a file run, straight from its Parquet output."""
    file = session.get(StoredFile, run.output_file_id) if run.output_file_id else None
    if file is None:
        raise Conflict("no_output", "This run has no result file. Use the stored predictions instead.")
    filters = [("predicted", "=", predicted)] if predicted else None
    table = pq.read_table(storage.resolve(file.area, file.relative_path), filters=filters)
    return {"total": table.num_rows, "offset": offset, "limit": limit, "rows": table.slice(offset, limit).to_pylist()}
