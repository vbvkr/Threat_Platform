
"""
THREATSCOPE - Feature Importance Analysis

Analyses feature importance from the trained Random Forest
model and exports the results as a CSV file.

Run from the project root:

    python -m ml.feature_analysis
"""

import json
from pathlib import Path

import joblib
import pandas as pd


ROOT_DIR = Path(__file__).resolve().parent.parent

MODEL_PATH = ROOT_DIR / "backend" / "artifacts" / "best_model.pkl"
OUTPUT_DIR = ROOT_DIR / "ml" / "results"


def main():
    """Generate and save Random Forest feature importance."""

    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Model artifact not found: {MODEL_PATH}. "
            "Train the model first."
        )

    bundle = joblib.load(MODEL_PATH)

    model = bundle["model"]
    if hasattr(model, "steps"):
        model = model[-1]
    features = bundle["features"]

    if not hasattr(model, "feature_importances_"):
        raise ValueError(
            "The loaded model does not provide feature importances."
        )

    importance_values = model.feature_importances_

    if len(features) != len(importance_values):
        raise ValueError(
            "Feature names do not match the model importance values."
        )

    results = pd.DataFrame({
        "Feature": features,
        "Importance": importance_values,
    })

    results = results.sort_values(
        by="Importance",
        ascending=False,
    ).reset_index(drop=True)

    results.insert(
        0,
        "Rank",
        range(1, len(results) + 1),
    )

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    csv_path = OUTPUT_DIR / "feature_importance.csv"
    json_path = OUTPUT_DIR / "feature_importance.json"

    results.to_csv(
        csv_path,
        index=False,
    )

    with open(json_path, "w", encoding="utf-8") as file:
        json.dump(
            results.to_dict(orient="records"),
            file,
            indent=4,
        )

    print("\nTHREATSCOPE - FEATURE IMPORTANCE")
    print("=" * 55)

    print(
        results.to_string(
            index=False,
            formatters={
                "Importance": "{:.6f}".format,
            },
        )
    )

    print(f"\nCSV results saved to: {csv_path}")
    print(f"JSON results saved to: {json_path}")


if __name__ == "__main__":
    main()
