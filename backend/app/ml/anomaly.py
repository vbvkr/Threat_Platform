"""Anomaly detectors fitted on benign training flows only.

Scores say how unusual a flow is compared with the benign reference. They are not
probabilities and not evidence of an attack.
"""

import uuid
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import AppError
from app.ml import data
from app.ml.features import select_features
from app.ml.pipeline import AnomalyBundle, InputPipeline
from app.ml.training import SLUG, Progress, ResourceMonitor, measure_latency

TITLES = {
    "isolation_forest": "Isolation Forest",
    "local_outlier_factor": "Local Outlier Factor (novelty mode)",
    "one_class_svm": "One-Class SVM (RBF)",
}
# LOF and the SVM keep reference rows in the model, so their cost grows with this number.
DEFAULT_ROWS = {"isolation_forest": 50_000, "local_outlier_factor": 10_000, "one_class_svm": 5_000}
MAX_ROWS = {"isolation_forest": 300_000, "local_outlier_factor": 50_000, "one_class_svm": 15_000}
QUANTILES = (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99)
MAX_OBSERVATIONS = 6


class AnomalyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(None, max_length=100, pattern=SLUG)
    algorithm: Literal["isolation_forest", "local_outlier_factor", "one_class_svm"]
    split_id: uuid.UUID
    feature_set: Literal["full", "capture"] = "full"
    reference_rows: int | None = Field(None, ge=100, description="Benign training rows used as reference")
    target_false_positive_rate: float = Field(0.01, gt=0, le=0.2, description="Share of benign validation rows above the threshold")
    n_estimators: int = Field(200, ge=10, le=500, description="Isolation Forest only")
    max_samples: int = Field(1024, ge=16, le=8192, description="Isolation Forest only: rows per tree")
    n_neighbors: int = Field(20, ge=2, le=200, description="Local Outlier Factor only")
    nu: float = Field(0.01, gt=0, le=0.5, description="One-Class SVM only")
    seed: int = Field(42, ge=0, lt=2**31)

    @model_validator(mode="after")
    def resolve(self):
        limit = MAX_ROWS[self.algorithm]
        self.reference_rows = self.reference_rows or DEFAULT_ROWS[self.algorithm]
        if self.reference_rows > limit:
            raise ValueError(f"{self.algorithm} supports at most {limit} reference rows.")
        if self.name is None:
            self.name = f"{self.algorithm.replace('_', '-')}-{self.feature_set}"
        return self

    def hyperparameters(self) -> dict[str, Any]:
        own = {"isolation_forest": ("n_estimators", "max_samples"), "local_outlier_factor": ("n_neighbors",), "one_class_svm": ("nu",)}
        return {n: getattr(self, n) for n in own[self.algorithm]}


def _detector(config: AnomalyConfig, rows: int, threads: int):
    if config.algorithm == "isolation_forest":
        from sklearn.ensemble import IsolationForest

        return IsolationForest(n_estimators=config.n_estimators, max_samples=min(config.max_samples, rows),
                               random_state=config.seed, n_jobs=threads)
    if config.algorithm == "local_outlier_factor":
        from sklearn.neighbors import LocalOutlierFactor

        # novelty=True is required to score flows that were not part of the fit.
        return LocalOutlierFactor(n_neighbors=config.n_neighbors, novelty=True, n_jobs=threads)
    from sklearn.svm import OneClassSVM

    return OneClassSVM(nu=config.nu, kernel="rbf", gamma="scale")


def evaluate(bundle: AnomalyBundle, info: data.SplitInfo, split: str) -> dict:
    from sklearn.metrics import average_precision_score, roc_auc_score

    frame, labels, _ = data.load_rows(info, split, bundle.features)
    scores, attack = bundle.score(frame), labels != info.benign
    flagged = scores > bundle.threshold
    return {
        "rows": len(scores),
        "benign_false_positive_rate": round(float(flagged[~attack].mean()), 6),
        "attack_detection_rate": round(float(flagged[attack].mean()), 6),
        "roc_auc": round(float(roc_auc_score(attack, scores)), 6),
        "average_precision": round(float(average_precision_score(attack, scores)), 6),
        "attack_share_of_rows": round(float(attack.mean()), 6),
        "per_label": [
            {"label": str(n), "support": int((labels == n).sum()), "flagged_rate": round(float(flagged[labels == n].mean()), 6)}
            for n in np.unique(labels)
        ],
        "score_histogram": histogram(scores, attack, bundle.threshold),
        "latency": measure_latency(bundle, frame),
    }


def histogram(scores: np.ndarray, attack: np.ndarray, threshold: float) -> dict:
    low, high = np.percentile(scores, [0.5, 99.5])
    edges = np.linspace(low, max(high, threshold), 41)
    clipped = np.clip(scores, edges[0], edges[-1])
    return {"edges": edges.round(5).tolist(), "benign": np.histogram(clipped[~attack], edges)[0].tolist(),
            "attack": np.histogram(clipped[attack], edges)[0].tolist()}


def train(info: data.SplitInfo, config: AnomalyConfig, progress: Progress, threads: int) -> tuple[AnomalyBundle, dict]:
    features = select_features(info.preprocessor.features, config.feature_set)
    if not features:
        raise AppError("no_features", "This split has none of the capture-compatible features.", 422)
    with ResourceMonitor() as total:
        progress(None, None, "Loading benign reference rows")
        frame, labels, _ = data.load_rows(info, "train", features)
        benign = np.flatnonzero(labels == info.benign)
        if len(benign) > config.reference_rows:
            benign = np.sort(np.random.default_rng(config.seed).choice(benign, config.reference_rows, replace=False))
        reference = frame.iloc[benign].reset_index(drop=True)
        pipeline = InputPipeline.fit(reference, info.preprocessor, features, "log_standard", config.feature_set == "capture")
        progress(None, None, f"Fitting {TITLES[config.algorithm]}")
        with ResourceMonitor() as fitting:
            detector = _detector(config, len(reference), threads).fit(pipeline.transform_frame(reference))
        cleaned = pipeline.clean(reference)
        stats = {n: {f"p{int(q * 100):02d}": float(v) for q, v in cleaned[n].quantile(QUANTILES).items()} for n in features}
        bundle = AnomalyBundle(detector, pipeline, 0.0, stats)

        progress(None, None, "Calibrating the threshold on benign validation rows")
        frame, labels, _ = data.load_rows(info, "validation", features)
        normal = bundle.score(frame[labels == info.benign])
        bundle.threshold = float(np.quantile(normal, 1 - config.target_false_positive_rate))
        validation = evaluate(bundle, info, "validation")
    return bundle, {
        "train_rows": len(reference),
        "reference": "benign training rows only",
        "threshold": bundle.threshold,
        "threshold_rule": f"{1 - config.target_false_positive_rate:.4g} quantile of benign validation scores",
        "fit": fitting.report(), "total": total.report(), "validation": validation,
    }


def observations(bundle: AnomalyBundle, values: pd.Series) -> list[dict]:
    """Which measurements lie furthest outside the benign reference. Descriptive, not causal."""
    found = []
    for name, stats in bundle.reference.items():
        value = values.get(name)
        if value is None or not np.isfinite(value):
            continue
        low, high, middle = stats["p01"], stats["p99"], stats["p50"]
        if low <= value <= high:
            continue
        limit = high if value > high else low
        # Distance on a log scale relative to the reference spread, comparable between units.
        scale = lambda v: np.sign(v) * np.log1p(abs(v))  # noqa: E731
        spread = max(scale(high) - scale(low), 0.1)
        found.append({
            "feature": name, "value": float(value), "direction": "above" if value > high else "below",
            "reference_p01": low, "reference_median": middle, "reference_p99": high,
            "distance": round(float(abs(scale(value) - scale(limit)) / spread), 4),
        })
    return sorted(found, key=lambda o: -o["distance"])[:MAX_OBSERVATIONS]


def compare(bundle: AnomalyBundle, values: dict[str, Any]) -> list[dict]:
    """Every measurement next to the benign reference distribution."""
    rows = []
    for name, stats in bundle.reference.items():
        value = values.get(name)
        known = isinstance(value, (int, float)) and np.isfinite(value)
        rows.append({
            "feature": name, "value": float(value) if known else None, "reference": stats,
            "position": None if not known else "above p99" if value > stats["p99"] else "below p01" if value < stats["p01"] else "within p01-p99",
        })
    return rows
