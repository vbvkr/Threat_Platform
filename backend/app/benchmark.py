"""Reproducible Phase 2 benchmark. Run inside backend: python -m app.benchmark <stage>

Every stage uses the same services and job workers as the API. Finished steps are found by their
configuration and skipped, so an interrupted benchmark continues where it stopped.

  pilot      compare a few settings per algorithm on a 60,000-row subset, scored on validation rows
  full       train the best setting of each algorithm on all training rows, for classes and for binary
  ensemble   soft voting, weighted voting and stacking of the three best class models
  labels     the best algorithm on all 33 detailed labels
  capture    reduced-feature models that packet captures can feed
  anomaly    anomaly detectors for both feature sets
  test       one final test evaluation for every registered model
  activate   put the models with the best validation results into use
"""

import argparse
import json
import sys
import uuid
from typing import Any

from sqlalchemy import select

from app.cli import wait_for
from app.core.config import get_settings
from app.core.errors import AppError, Conflict
from app.core.logging import configure_logging
from app.core.storage import ensure_areas
from app.database.session import session_scope
from app.ml.anomaly import AnomalyConfig
from app.ml.training import EnsembleConfig, TrainingConfig
from app.models import ModelVersion, TrainingRun
from app.network.compatibility import primary_split
from app.services import registry, training

PILOT_ROWS = 60_000
SEARCH: dict[str, list[dict[str, Any]]] = {
    "xgboost": [
        {"hyperparameters": {"max_depth": 8}},
        {"hyperparameters": {"max_depth": 6}},
        {"hyperparameters": {"max_depth": 10, "min_child_weight": 3}},
    ],
    "lightgbm": [
        {"hyperparameters": {"num_leaves": 63}},
        {"hyperparameters": {"num_leaves": 31, "learning_rate": 0.1}},
        {"hyperparameters": {"num_leaves": 127, "min_child_samples": 40}},
    ],
    "catboost": [
        {"hyperparameters": {"depth": 8, "iterations": 300}},
        {"hyperparameters": {"depth": 6, "iterations": 400}},
    ],
    "random_forest": [
        {"hyperparameters": {"min_samples_leaf": 3}},
        {"hyperparameters": {"min_samples_leaf": 1, "max_features": 0.3}},
        {"hyperparameters": {"min_samples_leaf": 3, "max_features": 0.4}},
    ],
    "extra_trees": [
        {"hyperparameters": {"min_samples_leaf": 3}},
        {"hyperparameters": {"min_samples_leaf": 1, "max_features": 0.4}},
        {"hyperparameters": {"min_samples_leaf": 3, "max_features": 0.6}},
    ],
    "logistic_regression": [
        {"hyperparameters": {"C": 1.0}},
        {"hyperparameters": {"C": 10.0}},
        {"hyperparameters": {"C": 1.0}, "transform": "standard"},
    ],
    "mlp": [
        {"hyperparameters": {"hidden_layers": [128, 64]}},
        {"hyperparameters": {"hidden_layers": [256, 128], "alpha": 0.001}},
        {"hyperparameters": {"hidden_layers": [128, 64]}, "class_weight": "none"},
    ],
}


def _split() -> uuid.UUID:
    with session_scope() as session:
        return primary_split(session)


def run(config, start) -> dict[str, Any]:
    """Return the finished run with this exact configuration, training it first when needed."""
    wanted = config.model_dump(mode="json")
    with session_scope() as session:
        for existing in session.scalars(select(TrainingRun).where(TrainingRun.name == config.name)):
            if existing.config == wanted and existing.result:
                return _report(existing)
    print(f"{config.name}: {json.dumps(wanted.get('hyperparameters') or {})}", flush=True)
    with session_scope() as session:
        record = start(session, config)
        run_id, job_id = record.id, record.job_id
    outcome = wait_for(job_id)
    if outcome["status"] != "completed":
        raise AppError("benchmark_step_failed", f"{config.name}: {outcome['error']}")
    with session_scope() as session:
        return _report(training.get_run(session, run_id))


def _report(record: TrainingRun) -> dict[str, Any]:
    validation = record.result["validation"]
    report = {"name": record.name, "model_version_id": str(record.model.id) if record.model else None, "config": record.config}
    keys = ("accuracy", "macro_f1", "benign_false_positive_rate", "attack_detection_rate", "roc_auc")
    report |= {k: validation[k] for k in keys if k in validation}
    report["fit_seconds"], report["train_rows"] = record.result["fit"]["seconds"], record.result.get("train_rows")
    print("  " + json.dumps({k: v for k, v in report.items() if k != "config"}), flush=True)
    return report


def _registered(result: dict) -> dict:
    with session_scope() as session:
        registry.register(session, uuid.UUID(result["model_version_id"]))
    return result


def pilot() -> dict[str, dict]:
    """The setting with the highest validation macro-F1 per algorithm."""
    split, best = _split(), {}
    for algorithm, options in SEARCH.items():
        results = [
            run(TrainingConfig(name=f"pilot-{algorithm.replace('_', '-')}", algorithm=algorithm, split_id=split,
                               train_rows=PILOT_ROWS, save_model=False, **o), training.start)
            for o in options
        ]
        best[algorithm] = max(results, key=lambda r: r["macro_f1"])["config"]
    return best


def _train(split, chosen: dict, target: str, feature_set: str = "full") -> dict:
    keep = {k: chosen[k] for k in ("algorithm", "hyperparameters", "transform", "class_weight")}
    return _registered(run(TrainingConfig(split_id=split, target=target, feature_set=feature_set, **keep), training.start))


def full() -> dict[str, list[dict]]:
    split, best = _split(), pilot()
    return {target: [_train(split, config, target) for config in best.values()] for target in ("class", "binary")}


def _ranked(target: str, feature_set: str = "full", kinds=("classifier",)) -> list[ModelVersion]:
    """Registered models by validation macro-F1. Test results are never used for a choice."""
    with session_scope() as session:
        models = session.scalars(
            select(ModelVersion).where(ModelVersion.target == target, ModelVersion.feature_set == feature_set,
                                       ModelVersion.kind.in_(kinds), ModelVersion.registered_at.is_not(None))
        ).all()
        key = "roc_auc" if target == "anomaly" else "macro_f1"
        return sorted(models, key=lambda m: -next(e.metrics[key] for e in m.evaluations if e.subset == "validation"))


def ensemble() -> list[dict]:
    members = [m.id for m in _ranked("class")[:3]]
    if len(members) < 3:
        raise AppError("not_ready", "Run the stage 'full' first.")
    results = []
    for method in ("soft_voting", "weighted_voting", "stacking"):
        config = EnsembleConfig(name=f"{method.replace('_', '-')}-class-full", method=method, member_ids=members)
        results.append(_registered(run(config, training.start_ensemble)))
    return results


def labels() -> dict:
    return _train(_split(), _ranked("class")[0].training_config, "label")


def capture() -> list[dict]:
    split = _split()
    return [_train(split, m.training_config, "class", "capture") for m in _ranked("class")[:3]]


def anomaly() -> list[dict]:
    split, algorithms = _split(), ("isolation_forest", "local_outlier_factor", "one_class_svm")
    return [
        _registered(run(AnomalyConfig(algorithm=a, split_id=split, feature_set=f), training.start_anomaly))
        for f in ("full", "capture") for a in algorithms
    ]


def test() -> list[dict]:
    with session_scope() as session:
        pending = [m.id for m in session.scalars(select(ModelVersion).where(ModelVersion.registered_at.is_not(None)))
                   if not any(e.subset == "test" for e in m.evaluations)]
    for model_id in pending:
        with session_scope() as session:
            job_id = training.start_test_evaluation(session, model_id).id
        outcome = wait_for(job_id)
        if outcome["status"] != "completed":
            raise AppError("benchmark_step_failed", str(outcome["error"]))
    return results_table()


def results_table() -> list[dict]:
    rows = []
    with session_scope() as session:
        for model in session.scalars(select(ModelVersion).where(ModelVersion.registered_at.is_not(None)).order_by(ModelVersion.trained_at)):
            metrics = {e.subset: e.metrics for e in model.evaluations if e.subset in ("validation", "test")}
            keys = ("accuracy", "macro_f1", "weighted_f1", "macro_pr_auc", "benign_false_positive_rate", "attack_detection_rate", "roc_auc")
            row = {"name": f"{model.name} v{model.version}", "target": model.target}
            for subset, values in metrics.items():
                row |= {f"{subset}_{k}": values[k] for k in keys if k in values}
            rows.append(row)
    return rows


def activate() -> list[dict]:
    """Choose by validation results. An ensemble must beat its best member by a clear margin."""
    chosen = {"flow-classifier": _ranked("class")[0], "capture-classifier": _ranked("class", "capture")[0],
              "flow-anomaly": _ranked("anomaly", kinds=("anomaly",))[0],
              "capture-anomaly": _ranked("anomaly", "capture", ("anomaly",))[0]}
    for candidate in _ranked("class", kinds=("ensemble",)):
        low = candidate.details["ensemble"]["improvement"]["confidence_interval_95"][0]
        if low >= 0.005:  # Smaller gains do not justify several times the latency and memory.
            chosen["flow-classifier"] = candidate
            break
    done = []
    for slot, model in chosen.items():
        with session_scope() as session:
            try:
                registry.activate(session, model.id)
            except Conflict as exc:
                if exc.code != "already_active":
                    raise
        done.append({"slot": slot, "model": f"{model.name} v{model.version}"})
    return done


STAGES = {"pilot": pilot, "full": full, "ensemble": ensemble, "labels": labels, "capture": capture,
          "anomaly": anomaly, "test": test, "activate": activate, "results": results_table}


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.benchmark", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("stages", nargs="+", choices=list(STAGES))
    args = parser.parse_args()
    configure_logging("WARNING", get_settings().log_format)
    ensure_areas()
    for stage in args.stages:
        try:
            result = STAGES[stage]()
        except AppError as exc:
            print(f"Error [{exc.code}] in {stage}: {exc.message}", file=sys.stderr)
            return 1
        print(json.dumps({stage: result}, indent=1, default=str), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
