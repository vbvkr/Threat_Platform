"""What a saved model contains, and the one transformation shared by training and inference."""

from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from app.core.errors import AppError
from app.data.preprocessing import FittedPreprocessor, clean_features
from app.ml.features import harmonise_padding

Transform = Literal["standard", "log_standard"]


class InputPipeline(BaseModel):
    """Phase 1 cleaning and median imputation, then scaling. Every statistic comes from training rows.

    standard:      the Phase 1 z-score, unchanged.
    log_standard:  sign(x) * log(1 + |x|) before the z-score. Flow measurements span nine orders of
                   magnitude, which linear models, neural networks and distance-based detectors cannot
                   use directly. Tree models do not need it.
    """

    model_config = ConfigDict(extra="forbid")

    base: FittedPreprocessor
    features: list[str]
    transform: Transform
    harmonise: bool
    means: dict[str, float]
    stds: dict[str, float]

    @classmethod
    def fit(cls, train: pd.DataFrame, base: FittedPreprocessor, features: list[str], transform: Transform,
            harmonise: bool) -> "InputPipeline":
        if transform == "standard" and not harmonise and set(features) <= set(base.means):
            means, stds = {n: base.means[n] for n in features}, {n: base.stds[n] for n in features}
            return cls(base=base, features=features, transform=transform, harmonise=harmonise, means=means, stds=stds)
        draft = cls(base=base, features=features, transform=transform, harmonise=harmonise, means={}, stds={})
        values = draft._unscaled(train)
        draft.means = {n: float(v) for n, v in zip(features, values.mean(axis=0))}
        draft.stds = {n: float(v) if v > 0 else 1.0 for n, v in zip(features, values.std(axis=0))}
        return draft

    def clean(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Raw values with impossible entries removed; missing values stay missing."""
        missing = [n for n in self.features if n not in frame.columns]
        if missing:
            raise AppError("missing_features", f"Required features are missing: {missing}", 422, {"missing": missing})
        try:
            cleaned = clean_features(frame[self.features], self.base.config)
        except (ValueError, TypeError) as exc:
            raise AppError("not_numeric", "Every feature value must be a number.", 422) from exc
        return harmonise_padding(cleaned) if self.harmonise else cleaned

    def _unscaled(self, frame: pd.DataFrame) -> np.ndarray:
        filled = self.clean(frame).fillna({n: self.base.medians[n] for n in self.features})
        values = filled.to_numpy(np.float64)
        return np.sign(values) * np.log1p(np.abs(values)) if self.transform == "log_standard" else values

    def transform_frame(self, frame: pd.DataFrame) -> np.ndarray:
        mean = np.array([self.means[n] for n in self.features])
        std = np.array([self.stds[n] for n in self.features])
        return ((self._unscaled(frame) - mean) / std).astype(np.float32)

    def describe(self) -> dict[str, Any]:
        return {
            "transform": self.transform,
            "padding_harmonised": self.harmonise,
            "imputation": self.base.config.missing_values,
            "fitted_on": "training split only",
            "phase1_config_hash": self.base.config.content_hash(),
            "features": self.features,
        }


def apply_temperature(proba: np.ndarray, temperature: float) -> np.ndarray:
    """Soften or sharpen probabilities. The predicted class never changes."""
    if temperature == 1.0:
        return proba
    logits = np.log(np.clip(proba, 1e-12, 1.0)) / temperature
    logits -= logits.max(axis=1, keepdims=True)
    scaled = np.exp(logits)
    return scaled / scaled.sum(axis=1, keepdims=True)


class ModelBundle:
    """A classifier with everything needed to use it on raw rows."""

    kind = "classifier"

    def __init__(self, estimator, pipeline: InputPipeline, classes: list[str], temperature: float = 1.0):
        self.estimator, self.pipeline, self.classes, self.temperature = estimator, pipeline, classes, temperature

    @property
    def features(self) -> list[str]:
        return self.pipeline.features

    def proba_matrix(self, x: np.ndarray) -> np.ndarray:
        """Uncalibrated class probabilities of transformed rows, in `classes` order."""
        raw = np.asarray(self.estimator.predict_proba(x), dtype=np.float64)
        if raw.ndim == 1:
            raw = np.column_stack([1 - raw, raw])
        return raw

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        return apply_temperature(self.proba_matrix(self.pipeline.transform_frame(frame)), self.temperature)


class EnsembleBundle:
    """Combines complete classifiers. Members keep their own preprocessing."""

    kind = "ensemble"

    def __init__(self, members: list[ModelBundle], classes: list[str], method: str,
                 weights: list[float] | None = None, meta=None, temperature: float = 1.0):
        self.members, self.classes, self.method = members, classes, method
        self.weights, self.meta, self.temperature = weights, meta, temperature

    @property
    def pipeline(self) -> InputPipeline:
        return self.members[0].pipeline

    @property
    def features(self) -> list[str]:
        return self.members[0].features

    def combine(self, probabilities: list[np.ndarray]) -> np.ndarray:
        if self.method == "stacking":
            return np.asarray(self.meta.predict_proba(stack_inputs(probabilities)), dtype=np.float64)
        weights = np.asarray(self.weights, dtype=np.float64)
        return np.tensordot(weights / weights.sum(), np.stack(probabilities), axes=1)

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        return apply_temperature(self.combine([m.predict_proba(frame) for m in self.members]), self.temperature)


def stack_inputs(probabilities: list[np.ndarray]) -> np.ndarray:
    return np.log(np.clip(np.hstack(probabilities), 1e-6, 1.0))


class AnomalyBundle:
    """A detector fitted on benign training flows. Higher scores are more unusual."""

    kind = "anomaly"

    def __init__(self, detector, pipeline: InputPipeline, threshold: float, reference: dict[str, dict[str, float]]):
        self.detector, self.pipeline, self.threshold, self.reference = detector, pipeline, threshold, reference

    @property
    def features(self) -> list[str]:
        return self.pipeline.features

    def score(self, frame: pd.DataFrame) -> np.ndarray:
        return -np.asarray(self.detector.score_samples(self.pipeline.transform_frame(frame)), dtype=np.float64)
