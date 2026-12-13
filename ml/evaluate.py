
"""
THREATSCOPE - Model Evaluation

Evaluates the saved Random Forest model using a labelled
test dataset that was not used for training.

Run from the project root:

    python -m ml.evaluate --data datasets/test_labelled.csv --label-column Label
"""

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    confusion_matrix,
    classification_report,
)


ROOT_DIR = Path(__file__).resolve().parent.parent

MODEL_PATH = ROOT_DIR / "backend" / "artifacts" / "best_model.pkl"


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate the saved ThreatScope model."
    )

    parser.add_argument("--data", required=True)
    parser.add_argument("--label-column", required=True)

    args = parser.parse_args()

    dataset_path = Path(args.data)

    if not dataset_path.is_absolute():
        dataset_path = ROOT_DIR / dataset_path

    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Test dataset not found: {dataset_path}"
        )

    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Trained model not found: {MODEL_PATH}. "
            "Train the model first."
        )

    bundle = joblib.load(MODEL_PATH)

    model = bundle["model"]
    features = bundle["features"]
    classes = bundle["classes"]

    df = pd.read_csv(
        dataset_path,
        low_memory=False,
    )

    df.columns = df.columns.astype(str).str.strip()

    if args.label_column not in df.columns:
        raise ValueError(
            f"Label column '{args.label_column}' was not found."
        )

    df = df.dropna(subset=[args.label_column]).copy()

    y_test = df[args.label_column].astype(str).str.strip()

    missing = [
        feature
        for feature in features
        if feature not in df.columns
    ]

    if missing:
        raise ValueError(
            f"Test dataset is missing required features: {missing}"
        )

    X_test = df[features].copy()

    try:
        X_test = X_test.astype(float)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "All model features in the test dataset must be numeric."
        ) from exc

    X_test = X_test.replace(
        [np.inf, -np.inf],
        np.nan,
    )

    if len(X_test) == 0:
        raise ValueError("The test dataset contains no usable rows.")

    unknown_labels = sorted(
        set(y_test.unique()) - set(classes)
    )

    if unknown_labels:
        raise ValueError(
            "Test data contains classes not present in the trained model: "
            f"{unknown_labels}"
        )

    predictions = model.predict(X_test)
    if bundle.get("encoded_classes"):
        predictions = np.asarray(classes)[predictions.astype(int)]

    accuracy = accuracy_score(
        y_test,
        predictions,
    )

    precision = precision_score(
        y_test,
        predictions,
        average="weighted",
        zero_division=0,
    )

    recall = recall_score(
        y_test,
        predictions,
        average="weighted",
        zero_division=0,
    )

    f1 = f1_score(
        y_test,
        predictions,
        average="weighted",
        zero_division=0,
    )

    matrix = confusion_matrix(
        y_test,
        predictions,
        labels=classes,
    )

    report = classification_report(
        y_test,
        predictions,
        labels=classes,
        output_dict=True,
        zero_division=0,
    )

    print("\nTHREATSCOPE - MODEL EVALUATION")
    print("=" * 55)

    print(f"Test samples: {len(X_test)}")
    print(f"Features: {len(features)}")
    print(f"Classes: {classes}")

    print(f"\nAccuracy:  {accuracy:.4f}")
    print(f"Precision: {precision:.4f}")
    print(f"Recall:    {recall:.4f}")
    print(f"F1 Score:  {f1:.4f}")

    print("\nCONFUSION MATRIX")
    print(matrix)

    print("\nCLASSIFICATION REPORT")
    print(
        classification_report(
            y_test,
            predictions,
            labels=classes,
            zero_division=0,
        )
    )

    results = {
        "model_name": bundle.get("model_name", "Unknown"),
        "test_dataset": dataset_path.name,
        "test_samples": int(len(X_test)),
        "features": len(features),
        "classes": [str(value) for value in classes],
        "accuracy": float(accuracy),
        "precision_weighted": float(precision),
        "recall_weighted": float(recall),
        "f1_weighted": float(f1),
        "confusion_matrix": matrix.tolist(),
        "classification_report": report,
    }

    output_dir = ROOT_DIR / "ml" / "results"
    output_dir.mkdir(parents=True, exist_ok=True)

    output_path = output_dir / "external_evaluation.json"

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(results, file, indent=4)

    print(f"\nEvaluation results saved to: {output_path}")


if __name__ == "__main__":
    main()
