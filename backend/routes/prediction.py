
"""
THREATPLATFORM - Prediction Routes

Handles individual and batch network traffic predictions,
along with information about the loaded ML model.
"""

import numpy as np
import pandas as pd

from fastapi import APIRouter, Body, HTTPException
from fastapi.concurrency import run_in_threadpool

from services.predictor import predictor, BENIGN


router = APIRouter(
    prefix="/prediction",
    tags=["Predictions"],
)


def check_model():
    if predictor.model is None:
        raise HTTPException(
            status_code=503,
            detail="Random Forest model is not loaded.",
        )


def validate_features(features: dict) -> dict:
    if not isinstance(features, dict):
        raise HTTPException(400, "Features must be a JSON object.")

    missing = [
        feature
        for feature in predictor.features
        if feature not in features
    ]

    if missing:
        raise HTTPException(
            400,
            detail={
                "message": "Required features are missing.",
                "missing_features": missing,
            },
        )

    validated = {}

    for feature in predictor.features:
        value = features[feature]

        if isinstance(value, bool):
            raise HTTPException(
                400,
                f"Feature '{feature}' must be numeric.",
            )

        try:
            value = float(value)
        except (TypeError, ValueError):
            raise HTTPException(
                400,
                f"Feature '{feature}' must be numeric.",
            )

        if not np.isfinite(value):
            raise HTTPException(
                400,
                f"Feature '{feature}' must be finite.",
            )

        validated[feature] = value

    return validated


async def execute_predictions(records: list) -> list:
    check_model()

    if not isinstance(records, list) or not records:
        raise HTTPException(400, "At least one record is required.")

    if len(records) > 1000:
        raise HTTPException(400, "Maximum batch size is 1000 records.")

    validated_records = [
        validate_features(record)
        for record in records
    ]

    df = pd.DataFrame(validated_records)

    try:
        labels, confidence = await run_in_threadpool(
            predictor.predict,
            df,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(500, f"Prediction failed: {str(exc)}")

    labels = np.asarray(labels)
    confidence = np.asarray(confidence)

    if len(labels) != len(records) or len(confidence) != len(records):
        raise HTTPException(500, "Prediction result count mismatch.")

    results = []

    for index, label in enumerate(labels):
        label = str(label)

        results.append({
            "record": index + 1,
            "prediction": label,
            "traffic_type": "Benign" if label == BENIGN else "Malicious",
            "confidence": round(float(confidence[index]), 4),
        })

    return results


@router.post("")
async def predict_single(payload: dict = Body(...)):
    """Predict one network traffic record."""

    features = payload.get("features")

    if features is None:
        raise HTTPException(
            400,
            "Request must contain a 'features' object.",
        )

    results = await execute_predictions([features])
    result = results[0]

    return {
        "success": True,
        **result,
    }


@router.post("/batch")
async def predict_batch(payload: dict = Body(...)):
    """Predict multiple network traffic records."""

    records = payload.get("records")

    results = await execute_predictions(records)

    malicious_count = sum(
        result["traffic_type"] == "Malicious"
        for result in results
    )

    benign_count = len(results) - malicious_count

    return {
        "success": True,
        "total_records": len(results),
        "malicious_count": malicious_count,
        "benign_count": benign_count,
        "risk_score": round(
            malicious_count / len(results) * 100,
            2,
        ),
        "predictions": results,
    }


@router.get("/model-info")
def model_information():
    """Return information about the loaded Random Forest model."""

    check_model()

    return {
        "model_name": predictor.model_name,
        "model_type": type(predictor.model).__name__,
        "status": "loaded",
        "total_features": len(predictor.features),
        "features": predictor.features,
        "total_classes": len(predictor.classes),
        "classes": predictor.classes,
        "benign_class": BENIGN,
        "model_version": predictor.metadata.get("model_version"),
        "synthetic": predictor.metadata.get("synthetic", False),
    }

@router.post('/explain')
async def explain_prediction(payload: dict = Body(...)):
    check_model()
    features=validate_features(payload.get('features'))
    try:
        from ml.shap_analysis import explain_record
        return await run_in_threadpool(explain_record,features)
    except (FileNotFoundError, ImportError) as exc:
        raise HTTPException(503,'SHAP resources are unavailable') from exc

@router.get('/evaluation')
def saved_evaluation():
    import json
    from pathlib import Path
    path=Path(__file__).resolve().parents[2]/'ml/results/model_evaluation.json'
    if not path.exists():
        raise HTTPException(404,'No completed evaluation available')
    return json.loads(path.read_text(encoding='utf-8'))
