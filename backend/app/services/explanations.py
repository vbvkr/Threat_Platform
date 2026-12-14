"""Cached explanations that always reference a model version, a feature schema and real inputs."""

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.ml import data, explain
from app.ml.artifacts import bundles
from app.models import Explanation, ModelVersion, Prediction
from app.services import jobs, registry

EXPLAINER_VERSION = "1"
MODEL_METHODS = ("shap_global", "permutation", "interactions", "disagreement")
SEED = 7


def cache_key(method: str, model_id, parameters: dict, inputs: dict | None = None) -> str:
    text = json.dumps([EXPLAINER_VERSION, method, str(model_id), parameters, inputs], sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


@lru_cache(maxsize=6)
def _reference(split_id: str, split: str, rows: int, per_label: bool) -> tuple[pd.DataFrame, np.ndarray]:
    """A fixed sample of real rows. per_label gives every label a similar share."""
    from app.database.session import session_scope

    with session_scope() as session:
        info = data.load_split_info(session, uuid.UUID(split_id))
    frame, labels, _ = data.load_rows(info, split)
    if per_label:
        rng, names = np.random.default_rng(SEED), np.unique(labels)
        size = max(1, rows // len(names))
        keep = np.sort(np.concatenate([
            rng.choice(p, min(len(p), size), replace=False) for p in (np.flatnonzero(labels == n) for n in names)]))
    else:
        keep = data.subsample(labels, rows, SEED, floor=1)
    return frame.iloc[keep].reset_index(drop=True), labels[keep]


def save(session: Session, key: str, method: str, model: ModelVersion, prediction_id: int | None, parameters: dict,
         compute: Callable[[], dict]) -> Explanation:
    find = select(Explanation).where(Explanation.cache_key == key)
    if existing := session.scalar(find):
        return existing
    start = time.perf_counter()
    result = compute()
    record = Explanation(
        cache_key=key, method=method, model_version_id=model.id, feature_schema_id=model.feature_schema_id,
        prediction_id=prediction_id, parameters=parameters, result=result, seconds=round(time.perf_counter() - start, 3),
    )
    try:
        with session.begin_nested():
            session.add(record)
    except IntegrityError:  # Another request stored the same explanation first.
        return session.scalar(find)
    session.commit()
    return record


def explain_prediction(session: Session, prediction_id: int, method: str, top: int) -> Explanation:
    prediction = session.get(Prediction, prediction_id)
    if prediction is None:
        raise NotFound("Prediction", prediction_id)
    model = registry.get_model(session, prediction.model_version_id)
    parameters = {"top": top}

    def compute() -> dict[str, Any]:
        bundle = bundles.get(model)
        row = pd.DataFrame([prediction.features], columns=bundle.features).astype(np.float64)
        background, _ = _reference(str(model.split_id), "train", explain.BACKGROUND_ROWS, True)
        if method == "lime":
            reference, _ = _reference(str(model.split_id), "train", explain.LIME_REFERENCE_ROWS, False)
            result = explain.lime_local(bundle, row, reference, top, SEED)
        else:
            result = explain.shap_local(bundle, model.algorithm, row, background, top)
        return {"predicted": prediction.predicted, "imputed_features": prediction.imputed_features, **result}

    return save(session, cache_key(method, model.id, parameters, {"prediction": prediction_id}), method, model, prediction_id, parameters, compute)


def comparable_models(session: Session, model: ModelVersion) -> list[ModelVersion]:
    """Registered classifiers that answer the same question from the same inputs, newest version of each name."""
    found = session.scalars(
        select(ModelVersion).where(
            ModelVersion.registered_at.is_not(None), ModelVersion.kind != "anomaly", ModelVersion.target == model.target,
            ModelVersion.feature_set == model.feature_set, ModelVersion.split_id == model.split_id,
        ).order_by(ModelVersion.name, ModelVersion.version.desc())
    ).all()
    newest: dict[str, ModelVersion] = {}
    for item in found:
        newest.setdefault(item.name, item)
    newest[model.name] = model
    return list(newest.values())[:12]


def prediction_disagreement(session: Session, prediction_id: int) -> dict[str, Any]:
    prediction = session.get(Prediction, prediction_id)
    if prediction is None:
        raise NotFound("Prediction", prediction_id)
    model = registry.get_model(session, prediction.model_version_id)
    votes = []
    for item in comparable_models(session, model):
        bundle = bundles.get(item)
        proba = bundle.predict_proba(pd.DataFrame([prediction.features], columns=bundle.features).astype(np.float64))[0]
        votes.append({"model_version_id": item.id, "name": item.name, "version": item.version,
                      "predicted": bundle.classes[int(proba.argmax())], "confidence": round(float(proba.max()), 6),
                      "probabilities": {c: round(float(p), 6) for c, p in zip(bundle.classes, proba)}})
    return {"prediction_id": prediction_id, "models": votes, "agree": len({v["predicted"] for v in votes}) == 1}


def start_model_explanation(session: Session, model_id: uuid.UUID, method: str):
    """Global explanations take seconds to minutes, so they run as jobs. Cached results return at once."""
    model = registry.get_model(session, model_id)
    if model.kind == "anomaly":
        raise AppError("not_supported", "Global explanations are available for classifiers.", 422)
    if method == "interactions" and model.algorithm != "xgboost":
        raise AppError("not_supported", "Feature interactions are available for XGBoost models only.", 422)
    if method == "disagreement" and len(comparable_models(session, model)) < 2:
        raise Conflict("nothing_to_compare", "Disagreement needs at least two registered comparable models.")
    job = jobs.enqueue(session, "model_explain", {"model_version_id": str(model_id), "method": method})
    session.commit()
    return job


def run_model_explanation(session: Session, model_id: uuid.UUID, method: str, progress) -> Explanation:
    model = registry.get_model(session, model_id)
    split = str(model.split_id)
    models = comparable_models(session, model) if method == "disagreement" else []
    rows = {"shap_global": explain.GLOBAL_ROWS, "interactions": explain.INTERACTION_ROWS}.get(method, explain.PERMUTATION_ROWS)
    parameters: dict[str, Any] = {"rows": rows, "source": "validation rows"}
    if models:
        parameters["models"] = sorted(f"{m.name} v{m.version}" for m in models)

    def compute() -> dict[str, Any]:
        progress(None, None, f"Computing {method.replace('_', ' ')}")
        bundle = bundles.get(model)
        balanced = method in ("shap_global", "interactions")
        sample, labels = _reference(split, "validation", rows, balanced)
        if method == "shap_global":
            background, _ = _reference(split, "train", explain.BACKGROUND_ROWS, True)
            return explain.shap_global(bundle, model.algorithm, sample, background)
        if method == "interactions":
            return explain.interactions(bundle, model.algorithm, sample)
        if method == "permutation":
            y, _ = data.encode(labels, model.label_mapping)
            return explain.permutation_importance(bundle, sample, y, 3, SEED, progress)
        names = [f"{m.name} v{m.version}" for m in models]
        result = explain.disagreement(names, [bundles.get(m).predict_proba(sample) for m in models], bundle.classes)
        for example in result["examples"]:
            example["true_label"] = str(labels[example["row"]])
        return result

    return save(session, cache_key(method, model.id, parameters), method, model, None, parameters, compute)
