"""Training, model registry, evaluation and deployment endpoints."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import Db, Paging
from app.core import storage
from app.core.errors import AppError, NotFound
from app.database.listing import paginate
from app.ml import algorithms, anomaly, metrics
from app.ml.anomaly import AnomalyConfig
from app.ml.training import EnsembleConfig, TrainingConfig
from app.models import ModelDeployment, ModelEvaluation, ModelVersion, TrainingRun
from app.models.ml import SLOTS
from app.schemas.api import JobOut, Page
from app.schemas.ml import (
    DeploymentOut,
    EvaluationOut,
    LogOut,
    ModelOut,
    ModelSummary,
    TrainingRunOut,
    TrainingRunSummary,
)
from app.services import jobs, registry, training

router = APIRouter(prefix="/ml", tags=["Machine learning"])
MAX_LOG_BYTES = 200_000
Target = Literal["binary", "class", "label", "anomaly"]


@router.get("/algorithms", summary="Supported algorithms with defaults and limits")
def list_algorithms() -> dict[str, Any]:
    """Everything a training form needs. Options that are not listed here are not supported."""
    return {
        "classifiers": algorithms.catalogue(),
        "anomaly_detectors": [
            {"key": k, "title": t, "default_reference_rows": anomaly.DEFAULT_ROWS[k], "max_reference_rows": anomaly.MAX_ROWS[k]}
            for k, t in anomaly.TITLES.items()
        ],
        "training_options": TrainingConfig.model_json_schema(),
        "anomaly_options": AnomalyConfig.model_json_schema(),
        "ensemble_options": EnsembleConfig.model_json_schema(),
        "metric_definitions": metrics.DEFINITIONS,
    }


@router.post("/training-runs/validate", summary="Check a configuration without starting it")
def validate_configuration(db: Db, body: TrainingConfig) -> TrainingConfig:
    """Returns the configuration with every default filled in."""
    training.load_split_info(db, body.split_id)
    return body


@router.post("/training-runs", status_code=202, response_model=TrainingRunOut, summary="Train a classifier")
def start_training(db: Db, body: TrainingConfig):
    """Queues one training job. Jobs run one at a time; follow and cancel them through /jobs."""
    return training.start(db, body)


@router.post("/ensembles", status_code=202, response_model=TrainingRunOut, summary="Combine trained classifiers")
def start_ensemble(db: Db, body: EnsembleConfig):
    return training.start_ensemble(db, body)


@router.get("/training-runs", response_model=Page[TrainingRunSummary])
def list_runs(
    db: Db, paging: Paging, algorithm: Annotated[str | None, Query(max_length=40)] = None, target: Target | None = None
):
    stmt = select(TrainingRun)
    if algorithm:
        stmt = stmt.where(TrainingRun.algorithm == algorithm)
    if target:
        stmt = stmt.where(TrainingRun.target == target)
    return paginate(db, stmt, paging, {"created_at": TrainingRun.created_at, "name": TrainingRun.name}, "created_at")


@router.get("/training-runs/{run_id}", response_model=TrainingRunOut)
def read_run(db: Db, run_id: uuid.UUID):
    return training.get_run(db, run_id)


@router.post("/training-runs/{run_id}/cancel", response_model=JobOut)
def cancel_run(db: Db, run_id: uuid.UUID):
    run = training.get_run(db, run_id)
    if run.job_id is None:
        raise NotFound("Job of training run", run_id)
    return jobs.request_cancel(db, run.job_id)


@router.get("/training-runs/{run_id}/logs", response_model=LogOut)
def read_logs(db: Db, run_id: uuid.UUID):
    """The end of the worker's log file."""
    run = training.get_run(db, run_id)
    path = storage.area_root("logs") / "jobs" / f"{run.job_id}.log"
    if run.job_id is None or not path.is_file():
        raise NotFound("Log of training run", run_id)
    size = path.stat().st_size
    with open(path, "rb") as handle:
        handle.seek(max(0, size - MAX_LOG_BYTES))
        text = handle.read().decode("utf-8", errors="replace")
    return {"job_id": run.job_id, "size_bytes": size, "truncated": size > MAX_LOG_BYTES, "text": text}


@router.get("/models", response_model=Page[ModelSummary], summary="Model registry")
def list_models(
    db: Db,
    paging: Paging,
    kind: Literal["classifier", "ensemble", "anomaly"] | None = None,
    target: Target | None = None,
    feature_set: Literal["full", "capture"] | None = None,
    registered: bool | None = None,
):
    stmt = select(ModelVersion)
    if kind:
        stmt = stmt.where(ModelVersion.kind == kind)
    if target:
        stmt = stmt.where(ModelVersion.target == target)
    if feature_set:
        stmt = stmt.where(ModelVersion.feature_set == feature_set)
    if registered is not None:
        stmt = stmt.where(ModelVersion.registered_at.is_not(None) if registered else ModelVersion.registered_at.is_(None))
    sortable = {"trained_at": ModelVersion.trained_at, "name": ModelVersion.name, "version": ModelVersion.version}
    return paginate(db, stmt, paging, sortable, "trained_at")


@router.get("/models/{model_id}", response_model=ModelOut)
def read_model(db: Db, model_id: uuid.UUID):
    return registry.get_model(db, model_id)


@router.post("/models/{model_id}/register", response_model=ModelOut)
def register_model(db: Db, model_id: uuid.UUID):
    """Accepts a trained candidate after its artifact has been verified and loaded."""
    return registry.register(db, model_id)


@router.post("/models/{model_id}/test-evaluation", status_code=202, response_model=JobOut)
def evaluate_on_test(db: Db, model_id: uuid.UUID):
    """Scores the held-out test rows. This is possible once per model, so the test set cannot guide tuning."""
    return training.start_test_evaluation(db, model_id)


@router.get("/models/{model_id}/evaluations", response_model=list[EvaluationOut])
def list_evaluations(db: Db, model_id: uuid.UUID, subset: Literal["validation", "test", "dataset"] | None = None):
    found = registry.get_model(db, model_id).evaluations
    return [e for e in found if subset is None or e.subset == subset]


@router.post("/models/{model_id}/activate", response_model=DeploymentOut)
def activate_model(db: Db, model_id: uuid.UUID):
    """Uses a registered model for new predictions. The slot follows from its kind and feature set."""
    return registry.activate(db, model_id)


@router.get("/deployments", summary="Active model per slot")
def list_deployments(db: Db) -> dict[str, DeploymentOut | None]:
    return {slot: registry.active_deployment(db, slot) for slot in SLOTS}


@router.get("/deployments/{slot}/history", response_model=list[DeploymentOut])
def deployment_history(db: Db, slot: str):
    registry.active_deployment(db, slot)
    return db.scalars(
        select(ModelDeployment).where(ModelDeployment.slot == slot).order_by(ModelDeployment.id.desc()).limit(200)
    ).all()


@router.post("/deployments/{slot}/rollback", response_model=DeploymentOut)
def rollback_deployment(db: Db, slot: str):
    """Returns to the model that was active before the current one."""
    return registry.rollback(db, slot)


@router.get("/comparison", summary="Measured results side by side, ready for charts")
def compare_models(
    db: Db,
    split_id: uuid.UUID,
    target: Literal["binary", "class", "label"] = "class",
    feature_set: Literal["full", "capture"] = "full",
    subset: Literal["validation", "test"] = "test",
    registered_only: bool = True,
) -> dict[str, Any]:
    """Only models with the same split, target and feature set are compared, because others answer a different question."""
    stmt = (
        select(ModelVersion, ModelEvaluation)
        .join(ModelEvaluation, ModelEvaluation.model_version_id == ModelVersion.id)
        .where(
            ModelVersion.split_id == split_id,
            ModelVersion.target == target,
            ModelVersion.feature_set == feature_set,
            ModelEvaluation.subset == subset,
        )
    )
    if registered_only:
        stmt = stmt.where(ModelVersion.registered_at.is_not(None))
    keys = (
        "accuracy", "macro_precision", "macro_recall", "macro_f1", "weighted_f1", "macro_pr_auc",
        "benign_false_positive_rate", "attack_detection_rate", "per_class",
    )
    rows = [
        {
            "model_version_id": model.id,
            "name": model.name,
            "version": model.version,
            "algorithm": model.algorithm,
            "kind": model.kind,
            "deployment_status": model.deployment_status,
            **{k: evaluation.metrics.get(k) for k in keys},
            "novel_rows_macro_f1": (evaluation.metrics.get("novel_rows_only") or {}).get("macro_f1"),
            "ece": evaluation.metrics["calibration"]["ece"],
            "training_seconds": (model.details.get("fit") or {}).get("seconds"),
            "peak_memory_mb": (model.details.get("total") or {}).get("peak_memory_mb"),
            "latency": evaluation.metrics.get("latency"),
            "artifact_bytes": model.artifact.size_bytes,
        }
        for model, evaluation in db.execute(stmt)
    ]
    if not rows:
        raise AppError("nothing_to_compare", "No evaluated model matches these filters.", 404)
    return {
        "split_id": split_id, "target": target, "feature_set": feature_set, "subset": subset,
        "models": sorted(rows, key=lambda r: -r["macro_f1"]),
        "metric_definitions": metrics.DEFINITIONS,
    }
