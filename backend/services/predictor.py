
"""
THREATPLATFORM - Multi-Model Prediction Service

Supports:
- Random Forest
- Gradient Boosting
- XGBoost
- Extra Trees
"""

import json
import sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import joblib
import numpy as np
import pandas as pd

from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parent.parent

MODEL_PATH = BACKEND_DIR / "artifacts" / "best_model.pkl"
if not MODEL_PATH.exists():
    MODEL_PATH = BACKEND_DIR / "artifacts" / "rf_model.pkl"
METADATA_PATH = BACKEND_DIR / "artifacts" / ("best_model_metadata.json" if MODEL_PATH.name == "best_model.pkl" else "model_metadata.json")

BENIGN = "Normal Traffic"

SUPPORTED_CLASSES = {
    "Normal Traffic",
    "DDoS",
    "DoS", "Brute Force", "Port Scanning", "Web Attacks", "Botnet", "Infiltration",
}


class Predictor:
    """Load a trained model and classify network traffic."""

    def __init__(self):
        self.model = None
        self.features = []
        self.classes = []
        self.model_name = "Unknown"
        self.metadata = {}

    def load(self):
        """Load model bundle and optional metadata."""

        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Model artifact not found: {MODEL_PATH}"
            )

        bundle = joblib.load(MODEL_PATH)

        if not isinstance(bundle, dict):
            raise ValueError("Invalid model bundle.")

        required = ["model", "features", "classes"]

        missing = [key for key in required if key not in bundle]

        if missing:
            raise ValueError(
                f"Model bundle missing keys: {missing}"
            )

        model = bundle["model"]
        features = list(bundle["features"])
        classes = list(bundle["classes"])

        if model is None or not features or not classes:
            raise ValueError("Model bundle is incomplete.")

        if not hasattr(model, "predict"):
            raise ValueError("Model does not support prediction.")

        if not hasattr(model, "predict_proba"):
            raise ValueError(
                "Model must support probability predictions."
            )

        if hasattr(model, "classes_"):
            model_classes = list(model.classes_)

            if not bundle.get("encoded_classes") and set(map(str, model_classes)) != set(map(str, classes)):
                raise ValueError(
                    "Model classes do not match bundle classes."
                )

        unsupported = set(map(str, classes)) - SUPPORTED_CLASSES

        if unsupported:
            raise ValueError(
                f"Unsupported model classes: {sorted(unsupported)}"
            )

        metadata = {}

        if METADATA_PATH.exists():
            try:
                with open(
                    METADATA_PATH,
                    "r",
                    encoding="utf-8",
                ) as file:
                    metadata = json.load(file)
            except (json.JSONDecodeError, OSError):
                metadata = {}

        self.encoded_classes = bundle.get("encoded_classes", False)
        self.model = model
        self.features = features
        self.classes = classes
        self.metadata = metadata
        self.model_name = metadata.get(
            "model_name",
            type(model).__name__,
        )

        print(
            f"ThreatPlatform model loaded: {self.model_name} | "
            f"{len(self.features)} features | "
            f"{len(self.classes)} classes"
        )

    def predict(self, df):
        """Return predicted labels and their confidence scores."""

        if self.model is None:
            raise RuntimeError("Prediction model is not loaded.")

        if not isinstance(df, pd.DataFrame):
            raise TypeError("Input must be a pandas DataFrame.")

        if df.empty:
            raise ValueError("The uploaded dataset contains no records.")

        df = df.copy()
        df.columns = df.columns.astype(str).str.strip()

        if df.columns.duplicated().any():
            raise ValueError(
                "Input contains duplicate column names."
            )

        missing = [
            feature for feature in self.features
            if feature not in df.columns
        ]

        if missing:
            raise ValueError(
                f"CSV is missing {len(missing)} required columns. "
                f"First few: {missing[:5]}"
            )

        X = df[self.features].copy()

        try:
            X = X.apply(pd.to_numeric, errors="raise")
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "Required model features must contain numeric values."
            ) from exc

        X = X.replace(
            [np.inf, -np.inf],
            np.nan,
        )

        labels = np.asarray(self.model.predict(X))

        probabilities = np.asarray(
            self.model.predict_proba(X)
        )

        if probabilities.ndim != 2:
            raise RuntimeError("Invalid probability output.")

        if probabilities.shape != (len(X), len(self.classes)):
            raise RuntimeError(
                "Prediction probability dimensions do not match model classes."
            )

        if not np.isfinite(probabilities).all():
            raise RuntimeError(
                "Model generated non-finite prediction probabilities."
            )

        if (
            (probabilities < -1e-7).any()
            or (probabilities > 1 + 1e-7).any()
        ):
            raise RuntimeError(
                "Model generated invalid probability values."
            )

        # Probability columns follow model.classes_ ordering.
        model_classes = list(self.model.classes_)
        class_indices = {
            str(label): index
            for index, label in enumerate(model_classes)
        }

        predicted_indices = np.argmax(probabilities, axis=1)

        predicted_labels = np.asarray([
            (self.classes[int(model_classes[index])] if self.encoded_classes else model_classes[index])
            for index in predicted_indices
        ])

        confidence = probabilities[
            np.arange(len(X)),
            predicted_indices,
        ]

        return predicted_labels, confidence


predictor = Predictor()
