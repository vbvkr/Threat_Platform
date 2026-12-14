"""Prediction, explanation, anomaly and model performance endpoints."""

import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
import pyarrow.parquet as pq
from fastapi import APIRouter, Query
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select

from app.api.deps import Db, Paging
from app.core import storage
from app.core.errors import Conflict, NotFound
from app.database.base import utcnow
from app.database.listing import paginate
from app.ml import anomaly as detectors
from app.ml.anomaly import AnomalyConfig
from app.ml.artifacts import bundles
from app.models import (
    AnomalyResult,
    Explanation,
    InferenceRun,
    ModelDeployment,
    ModelEvaluation,
    Prediction,
    PredictionFeedback,
    StoredFile,
)
from app.schemas.api import JobOut, Page
from app.schemas.ml import (
    AnomalyOut,
    AnomalySummary,
    BatchIn,
    DatasetRunIn,
    DeploymentOut,
    EvaluationSummary,
    ExplanationOut,
    ExplanationSummary,
    FeedbackIn,
    FeedbackOut,
    InferenceRunOut,
    LocalExplanationIn,
    ModelExplanationIn,
    PredictionOut,
    PredictionsOut,
    PredictionSummary,
    RecordIn,
    TrainingRunOut,
)
from app.services import explanations, inference, registry, training
from app.services.reports import csv_bytes

router = APIRouter()
predictions = APIRouter(prefix="/inference", tags=["Inference"])
explaining = APIRouter(prefix="/explanations", tags=["Explainability"])
anomalies = APIRouter(prefix="/anomalies", tags=["Anomaly detection"])
performance = APIRouter(prefix="/performance", tags=["Model performance"])
Source = Literal["single", "batch", "dataset", "capture", "replay", "live", "reanalysis"]


def _get(db, model, identifier, title: str):
    record = db.get(model, identifier)
    if record is None:
        raise NotFound(title, identifier)
    return record


def _with_predictions(db, run: InferenceRun) -> dict[str, Any]:
    rows = db.scalars(select(Prediction).where(Prediction.run_id == run.id).order_by(Prediction.row)).all()
    return {"run": run, "predictions": rows}


@predictions.post("/single", status_code=201, response_model=PredictionsOut)
def predict_single(db: Db, body: RecordIn):
    """Every feature name of the model's schema is required. A null value is imputed and listed in the answer."""
    return _with_predictions(
        db, inference.predict_records(db, [body.features], body.model_version_id, body.anomaly, "single")
    )


@predictions.post("/batch", status_code=201, response_model=PredictionsOut)
def predict_batch(db: Db, body: BatchIn):
    return _with_predictions(
        db, inference.predict_records(db, body.records, body.model_version_id, body.anomaly, "batch")
    )


@predictions.post("/datasets", status_code=202, response_model=InferenceRunOut, summary="Predict a stored CSV or Parquet file")
def predict_dataset(db: Db, body: DatasetRunIn):
    """Queues a job. Provided labels are evaluated, and overlap with the training data is reported."""
    return inference.start_dataset_run(
        db, body.dataset_id, body.version, body.model_version_id, body.anomaly, body.label_column
    )


@predictions.get("/runs", response_model=Page[InferenceRunOut], summary="Processing history")
def list_runs(
    db: Db, paging: Paging, source: Source | None = None, model_version_id: uuid.UUID | None = None,
    status: Literal["pending", "running", "completed", "failed", "cancelled"] | None = None,
):
    stmt = select(InferenceRun)
    if source:
        stmt = stmt.where(InferenceRun.source == source)
    if model_version_id:
        stmt = stmt.where(InferenceRun.model_version_id == model_version_id)
    if status:
        stmt = stmt.where(InferenceRun.status == status)
    return paginate(db, stmt, paging, {"created_at": InferenceRun.created_at, "row_count": InferenceRun.row_count}, "created_at")


@predictions.get("/runs/{run_id}", response_model=InferenceRunOut)
def read_run(db: Db, run_id: uuid.UUID):
    return _get(db, InferenceRun, run_id, "Inference run")


@predictions.get("/runs/{run_id}/predictions", response_model=Page[PredictionSummary])
def list_predictions(
    db: Db, run_id: uuid.UUID, paging: Paging, predicted: Annotated[str | None, Query(max_length=100)] = None
):
    _get(db, InferenceRun, run_id, "Inference run")
    stmt = select(Prediction).where(Prediction.run_id == run_id)
    if predicted:
        stmt = stmt.where(Prediction.predicted == predicted)
    return paginate(db, stmt, paging, {"row": Prediction.row, "confidence": Prediction.confidence}, "row")


@predictions.get("/runs/{run_id}/rows", summary="All results of a file run")
def read_rows(
    db: Db, run_id: uuid.UUID, offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=500)] = 100,
    predicted: Annotated[str | None, Query(max_length=100)] = None,
) -> dict[str, Any]:
    return inference.read_rows(db, _get(db, InferenceRun, run_id, "Inference run"), offset, limit, predicted)


@predictions.post("/runs/{run_id}/rows/{row}", response_model=PredictionOut, summary="Save one row as a prediction record")
def store_row(db: Db, run_id: uuid.UUID, row: int):
    """Needed only to explain or review rows beyond the automatically stored ones."""
    return inference.store_row(db, _get(db, InferenceRun, run_id, "Inference run"), row)


@predictions.get("/runs/{run_id}/download", response_class=FileResponse)
def download_run(db: Db, run_id: uuid.UUID, format: Literal["parquet", "csv"] = "parquet"):
    """The stored result file, or the same rows as CSV."""
    run = _get(db, InferenceRun, run_id, "Inference run")
    file = db.get(StoredFile, run.output_file_id) if run.output_file_id else None
    if file is None:
        raise Conflict("no_output", "This run has no result file.")
    path = storage.resolve(file.area, file.relative_path)
    if format == "csv":
        return StreamingResponse(_csv_parts(path), media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="predictions-{run_id}.csv"'})
    return FileResponse(path, filename=f"predictions-{run_id}.parquet")


def _csv_parts(path: Path) -> Iterator[bytes]:
    """In batches, because a result can have millions of rows."""
    with pq.ParquetFile(path) as file:
        columns = file.schema_arrow.names
        yield csv_bytes(columns, [])
        for batch in file.iter_batches(batch_size=20_000):
            yield csv_bytes(columns, list(zip(*(batch.column(c).to_pylist() for c in columns))), header=False)


@predictions.get("/predictions/{prediction_id}", response_model=PredictionOut)
def read_prediction(db: Db, prediction_id: int):
    return _get(db, Prediction, prediction_id, "Prediction")


@predictions.get("/predictions/{prediction_id}/disagreement", summary="What comparable models predict for the same input")
def read_disagreement(db: Db, prediction_id: int) -> dict[str, Any]:
    return explanations.prediction_disagreement(db, prediction_id)


@predictions.post("/predictions/{prediction_id}/feedback", status_code=201, response_model=FeedbackOut)
def add_feedback(db: Db, prediction_id: int, body: FeedbackIn):
    """Records an analyst's verdict. It never changes the model or the prediction."""
    _get(db, Prediction, prediction_id, "Prediction")
    record = PredictionFeedback(prediction_id=prediction_id, verdict=body.verdict, note=body.note)
    db.add(record)
    db.commit()
    return record


@predictions.get("/predictions/{prediction_id}/feedback", response_model=list[FeedbackOut])
def list_feedback(db: Db, prediction_id: int):
    _get(db, Prediction, prediction_id, "Prediction")
    return db.scalars(
        select(PredictionFeedback).where(PredictionFeedback.prediction_id == prediction_id).order_by(PredictionFeedback.id)
    ).all()


@explaining.post("/predictions", status_code=201, response_model=ExplanationOut, summary="Explain one prediction")
def explain_prediction(db: Db, body: LocalExplanationIn):
    """Repeated requests return the stored explanation."""
    return explanations.explain_prediction(db, body.prediction_id, body.method, body.top)


@explaining.post("/models", status_code=202, response_model=JobOut, summary="Explain a whole model")
def explain_model(db: Db, body: ModelExplanationIn):
    return explanations.start_model_explanation(db, body.model_version_id, body.method)


@explaining.get("", response_model=Page[ExplanationSummary])
def list_explanations(
    db: Db, paging: Paging, model_version_id: uuid.UUID | None = None, prediction_id: int | None = None,
    method: Annotated[str | None, Query(max_length=32)] = None,
):
    stmt = select(Explanation)
    if model_version_id:
        stmt = stmt.where(Explanation.model_version_id == model_version_id)
    if prediction_id:
        stmt = stmt.where(Explanation.prediction_id == prediction_id)
    if method:
        stmt = stmt.where(Explanation.method == method)
    return paginate(db, stmt, paging, {"created_at": Explanation.created_at}, "created_at")


@explaining.get("/{explanation_id}", response_model=ExplanationOut)
def read_explanation(db: Db, explanation_id: uuid.UUID):
    return _get(db, Explanation, explanation_id, "Explanation")


@anomalies.post("/detectors", status_code=202, response_model=TrainingRunOut, summary="Fit a detector on benign traffic")
def train_detector(db: Db, body: AnomalyConfig):
    return training.start_anomaly(db, body)


@anomalies.get("", response_model=Page[AnomalySummary], summary="Anomaly results")
def list_anomalies(
    db: Db, paging: Paging, flagged: bool | None = True, run_id: uuid.UUID | None = None,
    detector_id: uuid.UUID | None = None,
):
    stmt = select(AnomalyResult)
    if flagged is not None:
        stmt = stmt.where(AnomalyResult.is_anomaly.is_(flagged))
    if run_id:
        stmt = stmt.where(AnomalyResult.run_id == run_id)
    if detector_id:
        stmt = stmt.where(AnomalyResult.detector_id == detector_id)
    return paginate(db, stmt, paging, {"created_at": AnomalyResult.created_at, "score": AnomalyResult.score}, "created_at")


@anomalies.get("/{result_id}", response_model=AnomalyOut)
def read_anomaly(db: Db, result_id: int):
    return _get(db, AnomalyResult, result_id, "Anomaly result")


@anomalies.get("/{result_id}/comparison", summary="Compare with the benign reference traffic")
def compare_anomaly(db: Db, result_id: int) -> dict[str, Any]:
    result = _get(db, AnomalyResult, result_id, "Anomaly result")
    detector = registry.get_model(db, result.detector_id)
    return {
        "anomaly_id": result.id, "detector": {"id": detector.id, "name": detector.name, "version": detector.version},
        "score": result.score, "threshold": result.threshold, "is_anomaly": result.is_anomaly,
        "reference": f"{detector.details['train_rows']:,} {detector.details['reference']}",
        "features": detectors.compare(bundles.get(detector), result.features),
        "note": "Unusual is not the same as malicious. Values are compared with benign training traffic only.",
    }


@performance.get("/models/{model_id}", summary="How a model behaves in use")
def model_performance(db: Db, model_id: uuid.UUID, days: Annotated[int, Query(ge=1, le=365)] = 30) -> dict[str, Any]:
    """Totals cover every processed row. Accuracy appears only where real labels exist."""
    model = registry.get_model(db, model_id)
    since = utcnow() - timedelta(days=days)
    runs = db.scalars(
        select(InferenceRun).where(
            InferenceRun.model_version_id == model_id, InferenceRun.created_at >= since, InferenceRun.status == "completed"
        ).order_by(InferenceRun.created_at)
    ).all()
    classes: Counter[str] = Counter()
    histogram, edges = np.zeros(inference.CONFIDENCE_BINS, np.int64), None
    daily: dict[str, dict[str, Any]] = {}
    rows = seconds = 0
    for run in runs:
        if not run.summary.get("predicted_classes"):
            continue
        classes.update(run.summary["predicted_classes"])
        edges = run.summary["confidence_histogram"]["edges"]
        histogram += np.array(run.summary["confidence_histogram"]["counts"])
        rows += run.row_count
        seconds += run.summary["inference_seconds"]
        day = daily.setdefault(run.created_at.date().isoformat(), {"rows": 0, "attacks": 0})
        day["rows"] += run.row_count
        day["attacks"] += sum(n for c, n in run.summary["predicted_classes"].items() if c != "Benign")
    feedback = db.execute(
        select(PredictionFeedback.verdict, func.count())
        .join(Prediction, PredictionFeedback.prediction_id == Prediction.id)
        .where(Prediction.model_version_id == model_id, PredictionFeedback.created_at >= since)
        .group_by(PredictionFeedback.verdict)
    ).all()
    evaluations = db.scalars(
        select(ModelEvaluation).where(ModelEvaluation.model_version_id == model_id).order_by(ModelEvaluation.created_at)
    ).all()
    summary_keys = ("rows", "accuracy", "macro_f1", "benign_false_positive_rate", "attack_detection_rate", "roc_auc")
    return {
        "model": {"id": model.id, "name": model.name, "version": model.version, "deployment_status": model.deployment_status},
        "period_days": days, "runs": len(runs), "rows": rows,
        "prediction_distribution": dict(classes),
        "confidence_distribution": {"edges": edges, "counts": histogram.tolist()} if edges else None,
        "detection_frequency": [{"date": d, **v} for d, v in sorted(daily.items())],
        "mean_latency_ms_per_row": round(1000 * seconds / rows, 5) if rows else None,
        "analyst_feedback": {"counts": {v: n for v, n in feedback},
                             "note": "Verdicts of reviewed predictions only. They are not a random sample, so no accuracy is derived."},
        "evaluations": [
            {**EvaluationSummary.model_validate(e).model_dump(), **{k: e.metrics.get(k) for k in summary_keys}} for e in evaluations
        ],
        "drift_detection": None,
    }


@performance.get("/active", summary="Active model versions and when they changed")
def active_models(db: Db) -> dict[str, Any]:
    history = db.scalars(select(ModelDeployment).order_by(ModelDeployment.id.desc()).limit(50)).all()
    items = [DeploymentOut.model_validate(d) for d in history]
    return {"active": [i for i in items if i.deactivated_at is None], "recent_changes": items, "generated_at": datetime.now().astimezone()}


for part in (predictions, explaining, anomalies, performance):
    router.include_router(part)
