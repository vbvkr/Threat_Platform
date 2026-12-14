"""Training configuration and the model-building steps. No database access here."""

import threading
import time
import uuid
from collections.abc import Callable
from typing import Any, Literal

import numpy as np
import pandas as pd
import psutil
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app.core.errors import AppError
from app.ml import data, metrics
from app.ml.algorithms import ALGORITHMS, fit_estimator
from app.ml.features import select_features
from app.ml.pipeline import EnsembleBundle, InputPipeline, ModelBundle, apply_temperature, stack_inputs

Progress = Callable[[int | None, int | None, str], None]
SLUG = r"^[a-z0-9][a-z0-9-]*$"
LATENCY_ROWS, BATCH_ROWS = 100, 10_000


class ValidationStrategy(BaseModel):
    """holdout: score once on the split's validation part.

    blocked_cv additionally cross-validates inside the training part, keeping neighbouring rows together.
    """

    model_config = ConfigDict(extra="forbid")
    strategy: Literal["holdout", "blocked_cv"] = "holdout"
    folds: int = Field(3, ge=2, le=5)


class TrainingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(None, max_length=100, pattern=SLUG, description="Model name; versions are numbered")
    algorithm: str
    split_id: uuid.UUID
    target: Literal["binary", "class", "label"] = "class"
    feature_set: Literal["full", "capture"] = "full"
    hyperparameters: dict[str, Any] = Field(default_factory=dict)
    transform: Literal["auto", "standard", "log_standard"] = "auto"
    class_weight: Literal["none", "balanced", "sqrt_balanced"] = "sqrt_balanced"
    train_rows: int | None = Field(None, ge=100, description="Stratified subset of the training part; null uses all")
    validation: ValidationStrategy = ValidationStrategy()
    calibrate: bool = True
    save_model: bool = Field(True, description="False keeps only the metrics, e.g. for a pilot search")
    seed: int = Field(42, ge=0, lt=2**31)

    @model_validator(mode="after")
    def resolve(self):
        """Fill in every default, so the stored configuration is complete."""
        algorithm = ALGORITHMS.get(self.algorithm)
        if algorithm is None:
            raise ValueError(f"Unknown algorithm. Choose one of {sorted(ALGORITHMS)}.")
        try:
            self.hyperparameters = algorithm.params.model_validate(self.hyperparameters).model_dump()
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
            raise ValueError(f"Invalid hyperparameters for {self.algorithm}. {problems}") from None
        if self.transform == "auto":
            self.transform = algorithm.default_transform
        if self.name is None:
            self.name = f"{self.algorithm.replace('_', '-')}-{self.target}-{self.feature_set}"
        return self


class EnsembleConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(max_length=100, pattern=SLUG)
    method: Literal["soft_voting", "weighted_voting", "stacking"]
    member_ids: list[uuid.UUID] = Field(min_length=2, max_length=4)
    folds: int = Field(3, ge=2, le=5, description="Used by stacking for out-of-fold predictions")
    seed: int = Field(42, ge=0, lt=2**31)


class ResourceMonitor:
    """Measured wall time, CPU time and peak memory of this process."""

    def __enter__(self):
        self._process, self._stop = psutil.Process(), threading.Event()
        self._cpu, self._start = self._process.cpu_times(), time.perf_counter()
        self.peak = self.base = self._process.memory_info().rss
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def _sample(self):
        while not self._stop.wait(0.2):
            self.peak = max(self.peak, self._process.memory_info().rss)

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join()
        self.seconds = time.perf_counter() - self._start
        cpu = self._process.cpu_times()
        self.cpu_seconds = cpu.user + cpu.system - self._cpu.user - self._cpu.system

    def report(self) -> dict:
        mb = 1024 * 1024
        return {"seconds": round(self.seconds, 2), "cpu_seconds": round(self.cpu_seconds, 2),
                "memory_before_mb": round(self.base / mb), "peak_memory_mb": round(self.peak / mb)}


def measure_latency(bundle, frame: pd.DataFrame) -> dict:
    """End-to-end prediction time including preprocessing, after one warm-up call."""
    call = bundle.score if bundle.kind == "anomaly" else bundle.predict_proba
    call(frame.iloc[:1])
    times = []
    for i in range(min(LATENCY_ROWS, len(frame))):
        row = frame.iloc[i : i + 1]
        start = time.perf_counter()
        call(row)
        times.append(time.perf_counter() - start)
    batch = frame.iloc[:BATCH_ROWS]
    start = time.perf_counter()
    call(batch)
    seconds = time.perf_counter() - start
    return {
        "single_row_median_ms": round(float(np.median(times)) * 1000, 3),
        "single_row_p95_ms": round(float(np.percentile(times, 95)) * 1000, 3),
        "batch_rows": len(batch),
        "batch_rows_per_second": round(len(batch) / seconds),
    }


def fit_temperature(y: np.ndarray, proba: np.ndarray, seed: int) -> tuple[float, dict]:
    """Choose a temperature on one half of the validation rows and accept it only if it helps the other half."""
    from scipy.optimize import minimize_scalar

    def best(index):
        loss = lambda t: metrics.calibration(y[index], apply_temperature(proba[index], float(np.exp(t))))["log_loss"]  # noqa: E731
        return float(np.exp(minimize_scalar(loss, bounds=(-1.5, 1.5), method="bounded").x))

    order = np.random.default_rng(seed).permutation(len(y))
    fit, check = order[::2], order[1::2]
    trial = best(fit)
    before = metrics.calibration(y[check], proba[check])
    after = metrics.calibration(y[check], apply_temperature(proba[check], trial))
    accepted = after["ece"] < before["ece"] and after["log_loss"] <= before["log_loss"]
    temperature = best(order) if accepted else 1.0
    return temperature, {
        "method": "temperature scaling", "accepted": accepted, "temperature": round(temperature, 4),
        "checked_on": "half of the validation rows, not used to choose the trial value",
        "ece_before": before["ece"], "ece_after": after["ece"],
    }


class Trainer:
    """Fits one algorithm on the training part of a split."""

    def __init__(self, info: data.SplitInfo, config: TrainingConfig, progress: Progress):
        self.info, self.config, self.progress = info, config, progress
        self.algorithm = ALGORITHMS[config.algorithm]
        self.params = self.algorithm.params.model_validate(config.hyperparameters)
        self.features = select_features(info.preprocessor.features, config.feature_set)
        if not self.features:
            raise AppError("no_features", "This split has none of the capture-compatible features.", 422)
        self.mapping = info.mapping(config.target)
        self.classes = sorted(set(self.mapping.values()))
        self.benign = info.benign_class(config.target)

    def load_train(self) -> None:
        self.progress(None, None, "Loading training rows")
        frame, labels, rows = data.load_rows(self.info, "train", self.features)
        keep = data.subsample(labels, self.config.train_rows, self.config.seed)
        self.frame = frame.iloc[keep].reset_index(drop=True)
        self.labels, self.source_rows = labels[keep], rows[keep]
        self.y, _ = data.encode(self.labels, self.mapping)
        if len(np.unique(self.y)) != len(self.classes):
            raise AppError("missing_classes", "The selected training rows do not contain every class.", 422)

    def fit(self, index: np.ndarray | None = None, stage: str = "Training") -> ModelBundle:
        """Fit on all loaded rows, or on a subset with preprocessing refitted on that subset only."""
        frame, y, base = self.frame, self.y, self.info.preprocessor
        if index is not None:
            frame, y = frame.iloc[index], y[index]
            cleaned = InputPipeline(base=base, features=self.features, transform=self.config.transform,
                                    harmonise=False, means={}, stds={}).clean(frame)
            base = base.model_copy(update={"medians": {**base.medians, **cleaned.median().to_dict()}, "means": {}, "stds": {}})
        pipeline = InputPipeline.fit(frame, base, self.features, self.config.transform, self.config.feature_set == "capture")
        self.progress(None, None, stage)
        estimator = fit_estimator(
            self.config.algorithm, self.params, pipeline.transform_frame(frame), y,
            data.class_weights(y, self.config.class_weight), self.config.seed,
            lambda done, total: self.progress(done, total, stage),
        )
        return ModelBundle(estimator, pipeline, self.classes)

    def out_of_fold(self, folds: int) -> tuple[np.ndarray, list[dict]]:
        """Predictions for every training row from models that never saw it."""
        proba, scores = np.zeros((len(self.y), len(self.classes))), []
        splits = data.block_folds(self.labels, self.source_rows, self.info.config.chunk_rows, folds, self.config.seed)
        for number, (fit, held_out) in enumerate(splits, 1):
            bundle = self.fit(fit, f"Cross-validation fold {number} of {folds}")
            proba[held_out] = bundle.predict_proba(self.frame.iloc[held_out])
            score = metrics.from_confusion(
                metrics.confusion(self.y[held_out], proba[held_out].argmax(1), len(self.classes)), self.classes
            )
            scores.append({"fold": number, "rows": len(held_out), "accuracy": score["accuracy"], "macro_f1": score["macro_f1"]})
        return proba, scores


def evaluate_split(bundle, info: data.SplitInfo, split: str, target: str) -> tuple[dict, np.ndarray, np.ndarray]:
    """Full metrics on the validation or test part. Returns (metrics, true codes, probabilities)."""
    frame, labels, _ = data.load_rows(info, split, bundle.features)
    y, classes = data.encode(labels, info.mapping(target))
    proba = bundle.predict_proba(frame)
    result = metrics.evaluate(
        y, proba, classes, info.benign_class(target), labels,
        data.near_duplicates(info, split), info.natural_weights(labels, split),
    )
    result["latency"] = measure_latency(bundle, frame)
    return result, y, proba


def convergence(estimator, params) -> dict:
    """Iterations used by optimisers that can stop early, and whether they reached their limit."""
    limit = getattr(params, "max_iter", None) if type(estimator).__name__ == "LogisticRegression" else getattr(params, "epochs", None)
    if limit is None:
        return {}
    used = int(np.max(estimator.n_iter_))
    return {"iterations": used, "stopped_at_iteration_limit": used >= limit}


def train(info: data.SplitInfo, config: TrainingConfig, progress: Progress) -> tuple[ModelBundle, dict]:
    with ResourceMonitor() as total:
        trainer = Trainer(info, config, progress)
        trainer.load_train()
        cross_validation = None
        if config.validation.strategy == "blocked_cv":
            _, scores = trainer.out_of_fold(config.validation.folds)
            values = [s["macro_f1"] for s in scores]
            cross_validation = {"folds": scores, "macro_f1_mean": round(float(np.mean(values)), 6),
                                "macro_f1_std": round(float(np.std(values, ddof=1)), 6)}
        with ResourceMonitor() as fitting:
            bundle = trainer.fit()
        progress(None, None, "Evaluating on validation rows")
        calibration = None
        if config.calibrate:
            frame, labels, _ = data.load_rows(info, "validation", bundle.features)
            y, _ = data.encode(labels, trainer.mapping)
            bundle.temperature, calibration = fit_temperature(y, bundle.predict_proba(frame), config.seed)
        validation, _, _ = evaluate_split(bundle, info, "validation", config.target)
    counts = np.bincount(trainer.y, minlength=len(trainer.classes))
    return bundle, {
        "train_rows": len(trainer.y),
        "train_class_counts": dict(zip(trainer.classes, counts.tolist())),
        "imbalance_ratio": round(float(counts.max() / counts.min()), 1),
        "fit": {**fitting.report(), **convergence(bundle.estimator, trainer.params)},
        "total": total.report(),
        "cross_validation": cross_validation,
        "calibration": calibration,
        "validation": validation,
    }


def macro_f1(y: np.ndarray, predicted: np.ndarray, k: int) -> float:
    return metrics.from_confusion(metrics.confusion(y, predicted, k), [str(i) for i in range(k)])["macro_f1"]


def paired_improvement(y, challenger: np.ndarray, reference: np.ndarray, k: int, seed: int, rounds: int = 300) -> dict:
    """Bootstrap interval of the macro-F1 difference on the same rows."""
    rng, differences = np.random.default_rng(seed), []
    for _ in range(rounds):
        pick = rng.integers(0, len(y), len(y))
        differences.append(macro_f1(y[pick], challenger[pick], k) - macro_f1(y[pick], reference[pick], k))
    low, high = np.percentile(differences, [2.5, 97.5])
    return {"macro_f1_difference": round(macro_f1(y, challenger, k) - macro_f1(y, reference, k), 6),
            "confidence_interval_95": [round(float(low), 6), round(float(high), 6)], "bootstrap_rounds": rounds}


def _weight_grid(n: int, steps: int = 10):
    def parts(left, slots):
        if slots == 1:
            yield (left,)
            return
        for value in range(left + 1):
            for rest in parts(left - value, slots - 1):
                yield (value, *rest)

    return [np.array(p) / steps for p in parts(steps, n)]


def build_ensemble(
    info: data.SplitInfo, config: EnsembleConfig, members: list[tuple[str, ModelBundle, TrainingConfig]], progress: Progress
) -> tuple[EnsembleBundle, dict]:
    """Combine trained classifiers. Components are chosen without ever touching the test part."""
    target, classes = members[0][2].target, members[0][1].classes
    bundles, k = [m[1] for m in members], len(classes)
    with ResourceMonitor() as total:
        progress(None, None, "Scoring members on validation rows")
        frame, labels, _ = data.load_rows(info, "validation", bundles[0].features)
        y, _ = data.encode(labels, info.mapping(target))
        probabilities = [b.predict_proba(frame) for b in bundles]
        member_f1 = [macro_f1(y, p.argmax(1), k) for p in probabilities]
        details: dict[str, Any] = {"member_validation_macro_f1": dict(zip([m[0] for m in members], member_f1))}
        ensemble = EnsembleBundle(bundles, classes, config.method, [1.0] * len(bundles))
        if config.method == "weighted_voting":
            order = np.random.default_rng(config.seed).permutation(len(y))
            halves = order[::2], order[1::2]
            stacked = np.stack(probabilities)
            grid = _weight_grid(len(bundles))
            choose = lambda rows: max(  # noqa: E731
                grid, key=lambda w: macro_f1(y[rows], np.tensordot(w, stacked[:, rows], axes=1).argmax(1), k))
            # Cross-fitted: each half is predicted with weights chosen on the other half.
            honest = np.empty(len(y), np.int64)
            for own, other in (halves, halves[::-1]):
                honest[own] = np.tensordot(choose(other), stacked[:, own], axes=1).argmax(1)
            ensemble.weights = choose(order).tolist()
            details["weights"] = ensemble.weights
            details["weights_chosen_on"] = "validation rows; the improvement below is cross-fitted over two halves"
            predicted = honest
        elif config.method == "stacking":
            from sklearn.linear_model import LogisticRegression

            inputs, train_y = [], None
            for number, (name, bundle, member) in enumerate(members, 1):
                stage = lambda d, t, m, n=number, title=name: progress(d, t, f"Member {n} ({title}): {m}")  # noqa: E731
                trainer = Trainer(info, member, stage)
                trainer.load_train()
                if train_y is not None and not np.array_equal(train_y, trainer.y):
                    raise AppError("members_differ", "Stacking needs members trained on the same rows.", 422)
                train_y = trainer.y
                proba, _ = trainer.out_of_fold(config.folds)
                inputs.append(apply_temperature(proba, bundle.temperature))
            progress(None, None, "Fitting the stacking model on out-of-fold predictions")
            ensemble.meta = LogisticRegression(C=0.1, max_iter=1000, random_state=config.seed).fit(
                stack_inputs(inputs), train_y, sample_weight=data.class_weights(train_y, "sqrt_balanced"))
            details["meta_model"] = f"logistic regression on {config.folds}-fold out-of-fold training predictions"
            predicted = ensemble.predict_proba(frame).argmax(1)
        else:
            predicted = ensemble.combine(probabilities).argmax(1)
        strongest = int(np.argmax(member_f1))
        details["compared_with"] = members[strongest][0]
        details["improvement"] = paired_improvement(y, predicted, probabilities[strongest].argmax(1), k, config.seed)
        progress(None, None, "Evaluating the ensemble")
        validation, _, _ = evaluate_split(ensemble, info, "validation", target)
    return ensemble, {"ensemble": details, "total": total.report(), "fit": total.report(), "calibration": None,
                      "cross_validation": None, "validation": validation}
