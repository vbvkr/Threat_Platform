"""Versioned preprocessing configuration and transformations fitted on training data only."""

import hashlib
import json
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.errors import AppError


class SplitRatios(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    train: float = Field(0.70, gt=0, lt=1)
    validation: float = Field(0.15, gt=0, lt=1)
    test: float = Field(0.15, gt=0, lt=1)

    @model_validator(mode="after")
    def total_is_one(self):
        if abs(self.train + self.validation + self.test - 1) > 1e-9:
            raise ValueError("Split ratios must add up to 1.")
        return self


class PreprocessingConfig(BaseModel):
    """Everything needed to reproduce a split and its transformation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Labels. Both columns are always excluded from the features.
    label_column: str = "Label"
    class_column: str | None = None
    label_map: dict[str, str] = Field(default_factory=dict, description="Detailed label -> broad class")
    benign_label: str = "Benign"

    # Cleaning
    valid_ranges: dict[str, tuple[float | None, float | None]] = Field(
        default_factory=dict, description="Values outside a range become missing"
    )
    infinite_values: Literal["missing"] = "missing"
    missing_values: Literal["median", "drop_rows"] = "median"
    drop_repeated_rows: bool = True
    drop_conflicting_rows: bool = True

    # Feature selection. Constant and identical columns are detected on training rows only.
    exclude_features: list[str] = Field(default_factory=list)
    drop_constant_features: bool = True
    drop_identical_features: bool = True
    scaling: Literal["none", "standard"] = "standard"

    # Sampling and splitting
    target_rows: int | None = Field(600_000, ge=10, description="None uses every eligible row")
    benign_share: float = Field(0.5, gt=0, lt=1)
    ratios: SplitRatios = SplitRatios()
    chunk_rows: int = Field(2_000, ge=1)
    min_chunks_per_label: int = Field(20, ge=3)
    seed: int = Field(20261214, ge=0, lt=2**32)

    def content_hash(self) -> str:
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


def clean_features(frame: pd.DataFrame, config: PreprocessingConfig) -> pd.DataFrame:
    """Turn infinite and physically impossible values into missing values. Needs no fitting."""
    result = {}
    for name in frame.columns:
        values = frame[name].to_numpy(dtype=np.float64, na_value=np.nan).copy()
        low, high = config.valid_ranges.get(name, (None, None))
        with np.errstate(invalid="ignore"):
            bad = np.isinf(values)
            if low is not None:
                bad |= values < low
            if high is not None:
                bad |= values > high
        values[bad] = np.nan
        result[name] = values
    return pd.DataFrame(result, index=frame.index)


class FittedPreprocessor(BaseModel):
    """Statistics learned from the training split, stored as plain JSON (no pickle)."""

    model_config = ConfigDict(extra="forbid")

    config: PreprocessingConfig
    features: list[str]
    dropped: dict[str, str]
    medians: dict[str, float]
    means: dict[str, float]
    stds: dict[str, float]
    fitted_rows: int

    @classmethod
    def fit(cls, train: pd.DataFrame, config: PreprocessingConfig) -> "FittedPreprocessor":
        """`train` must contain cleaned training rows only."""
        dropped: dict[str, str] = {}
        kept: list[str] = []
        seen: dict[int, list[str]] = {}
        for name in train.columns:
            if name in config.exclude_features:
                dropped[name] = "excluded by configuration"
                continue
            column = train[name]
            if column.notna().sum() == 0:
                dropped[name] = "no valid training values"
                continue
            if config.drop_constant_features and column.nunique(dropna=False) <= 1:
                dropped[name] = "constant in training data"
                continue
            if config.drop_identical_features:
                key = int(pd.util.hash_pandas_object(column, index=False).sum())
                twin = next((k for k in seen.get(key, []) if column.equals(train[k])), None)
                if twin:
                    dropped[name] = f"identical to {twin}"
                    continue
                seen.setdefault(key, []).append(name)
            kept.append(name)
        if not kept:
            raise AppError("no_features", "No usable features remain after selection.", 422)
        medians = train[kept].median()
        filled = train[kept].fillna(medians)
        stds = filled.std(ddof=0).replace(0.0, 1.0)
        return cls(
            config=config,
            features=kept,
            dropped=dropped,
            medians=medians.to_dict(),
            means=filled.mean().to_dict(),
            stds=stds.to_dict(),
            fitted_rows=len(train),
        )

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Select, clean, impute and scale. Missing columns are an error, never invented."""
        missing = [n for n in self.features if n not in frame.columns]
        if missing:
            raise AppError("missing_features", f"Required features are missing: {missing}", 422, {"missing": missing})
        cleaned = clean_features(frame[self.features], self.config)
        if self.config.missing_values == "drop_rows":
            cleaned = cleaned.dropna()
        else:
            cleaned = cleaned.fillna(self.medians)
        if self.config.scaling == "standard":
            cleaned = (cleaned - pd.Series(self.means)) / pd.Series(self.stds)
        return cleaned[self.features].astype(np.float32)
