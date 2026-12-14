"""Job bodies for machine learning and packet captures. Only job subprocesses import this module."""

import uuid
from typing import Any

from app.core import storage
from app.core.config import get_settings
from app.core.errors import AppError
from app.data import cic
from app.database.session import session_scope
from app.ml import anomaly, artifacts, training
from app.detection import engine
from app.ml.data import load_split_info
from app.models import DatasetSplit, FeatureSchema, ModelEvaluation, ModelVersion, TrainingRun
from app.services import captures, explanations, inference, reanalysis, registry, validation
from app.services import training as training_service
from app.services.schema_registry import register_schema


def _schema_id(session, run: TrainingRun, features: list[str]) -> uuid.UUID:
    """The split's own schema for the full set, a separate versioned schema for the capture set."""
    split_schema = session.get(DatasetSplit, run.split_id).feature_schema_id
    if run.feature_set == "full":
        return split_schema
    requirements = dict(session.get(FeatureSchema, split_schema).preprocessing_requirements)
    requirements["valid_ranges"] = {n: r for n, r in requirements.get("valid_ranges", {}).items() if n in features}
    requirements["padding"] = "flows whose largest payload is 6 bytes count as flows without payload"
    schema, _ = register_schema(
        session,
        "cic-capture-features",
        [{"name": n, "data_type": "float", "unit": cic.feature_unit(n)} for n in features],
        description="Features that packet captures reproduce with confirmed CICFlowMeter definitions",
        requirements=requirements,
    )
    return schema.id


def _store(session, run: TrainingRun, info, bundle, kind: str, result: dict, hyperparameters: dict, extra: dict) -> ModelVersion:
    anomalies = kind == "anomaly"
    kept = ("train_rows", "train_class_counts", "fit", "total", "calibration", "cross_validation")
    values = {
        "name": run.name,
        "kind": kind,
        "algorithm": run.algorithm,
        "target": run.target,
        "feature_set": run.feature_set,
        "run_id": run.id,
        "dataset_version_id": uuid.UUID(info.dataset_version_id),
        "split_id": run.split_id,
        "feature_schema_id": _schema_id(session, run, bundle.features),
        "classes": [] if anomalies else bundle.classes,
        "label_mapping": {} if anomalies else info.mapping(run.target),
        "preprocessing": bundle.pipeline.describe(),
        "hyperparameters": hyperparameters,
        "training_config": run.config,
        "details": {k: result.get(k) for k in kept} | extra,
    }
    return registry.store(session, bundle, values, result["validation"])


def _load_run(payload) -> tuple[uuid.UUID, dict, Any]:
    with session_scope() as session:
        run = training_service.get_run(session, uuid.UUID(payload["training_run_id"]))
        return run.id, run.config, load_split_info(session, run.split_id)


def _complete(run_id, info, bundle, kind, result, hyperparameters, extra, save=True) -> dict[str, Any]:
    with session_scope() as session:
        run = training_service.get_run(session, run_id)
        model = _store(session, run, info, bundle, kind, result, hyperparameters, extra) if save else None
        run.result = result
        return {
            "training_run_id": str(run_id),
            "model_version_id": str(model.id) if model else None,
            "validation_macro_f1": result["validation"].get("macro_f1"),
        }


def train_model(ctx, payload):
    run_id, raw, info = _load_run(payload)
    config = training.TrainingConfig.model_validate(raw)
    bundle, result = training.train(info, config, ctx.progress)
    ctx.progress(None, None, "Saving the model" if config.save_model else "Saving the results")
    return _complete(run_id, info, bundle, "classifier", result, config.hyperparameters, {}, config.save_model)


def train_ensemble(ctx, payload):
    run_id, raw, info = _load_run(payload)
    config = training.EnsembleConfig.model_validate(raw)
    members = []
    with session_scope() as session:
        for model in training_service.ensemble_members(session, config):
            path = storage.resolve(model.artifact.area, model.artifact.relative_path)
            bundle = artifacts.read_verified(path, model.artifact.sha256)
            member_config = training.TrainingConfig.model_validate(model.training_config)
            members.append((f"{model.name} v{model.version}", bundle, member_config))
    bundle, result = training.build_ensemble(info, config, members, ctx.progress)
    extra = {"ensemble": result["ensemble"]}
    return _complete(run_id, info, bundle, "ensemble", result, {"method": config.method}, extra)


def train_anomaly(ctx, payload):
    run_id, raw, info = _load_run(payload)
    config = anomaly.AnomalyConfig.model_validate(raw)
    bundle, result = anomaly.train(info, config, ctx.progress, get_settings().training_threads)
    extra = {k: result[k] for k in ("threshold", "threshold_rule", "reference")}
    return _complete(run_id, info, bundle, "anomaly", result, config.hyperparameters(), extra)


def test_model(ctx, payload):
    """The single final evaluation on the untouched test part."""
    model_id = uuid.UUID(payload["model_version_id"])
    ctx.progress(None, None, "Evaluating on the held-out test rows")
    with session_scope() as session:
        model = registry.get_model(session, model_id)
        if any(e.subset == "test" for e in model.evaluations):
            raise AppError("already_evaluated", "This model already has its final test result.", 409)
        info = load_split_info(session, model.split_id)
        bundle, target = artifacts.bundles.get(model), model.target
    if bundle.kind == "anomaly":
        result = anomaly.evaluate(bundle, info, "test")
    else:
        result, _, _ = training.evaluate_split(bundle, info, "test", target)
    with session_scope() as session:
        session.add(
            ModelEvaluation(model_version_id=model_id, subset="test", independence="held_out", metrics=result)
        )
    return {
        "model_version_id": str(model_id),
        "macro_f1": result.get("macro_f1"),
        "roc_auc": result.get("roc_auc"),
    }


def explain_model(ctx, payload):
    model_id = uuid.UUID(payload["model_version_id"])
    with session_scope() as session:
        record = explanations.run_model_explanation(session, model_id, payload["method"], ctx.progress)
        return {"explanation_id": str(record.id), "seconds": record.seconds}


ML_HANDLERS = {
    "model_train": train_model,
    "ensemble_train": train_ensemble,
    "anomaly_train": train_anomaly,
    "model_test": test_model,
    "model_explain": explain_model,
    "inference_dataset": lambda ctx, p: inference.run_dataset(uuid.UUID(p["inference_run_id"]), ctx.progress),
    "capture_analyse": lambda ctx, p: captures.analyse(uuid.UUID(p["capture_id"]), ctx.job_id, ctx.progress),
    "capture_replay": lambda ctx, p: captures.replay(uuid.UUID(p["session_id"]), ctx.job_id, ctx.progress),
    "detection_run": lambda ctx, p: engine.reprocess(
        uuid.UUID(p["capture_id"]) if p.get("capture_id") else None, uuid.UUID(p["session_id"]) if p.get("session_id") else None, ctx.progress),
    "validation_run": lambda ctx, p: validation.execute(uuid.UUID(p["validation_run_id"]), ctx.job_id, ctx.progress),
    "historical_analysis": lambda ctx, p: reanalysis.execute(uuid.UUID(p["analysis_id"]), ctx.job_id, ctx.progress),
}
