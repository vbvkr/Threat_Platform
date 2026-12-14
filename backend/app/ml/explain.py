"""SHAP, LIME, permutation importance and feature interactions with fixed budgets.

Explanations describe how a model used its inputs. They do not show why traffic was sent,
and they are not evidence of an attacker's intent.
"""

import warnings

import numpy as np
import pandas as pd

from app.core.errors import AppError
from app.ml import metrics
from app.ml.algorithms import ALGORITHMS

BACKGROUND_ROWS = 100  # reference rows for sampled explainers
GLOBAL_ROWS = 400
INTERACTION_ROWS = 50
LIME_REFERENCE_ROWS = 2_000
LIME_SAMPLES = 2_000
PERMUTATION_ROWS = 5_000
CAUTION = "Describes the model's use of its inputs. It is not proof of malicious intent or of a cause."


def filled(bundle, frame: pd.DataFrame) -> pd.DataFrame:
    """The values the model actually uses: cleaned, with missing entries replaced by training medians."""
    pipeline = bundle.pipeline
    return pipeline.clean(frame).fillna({n: pipeline.base.medians[n] for n in pipeline.features})


def method_for(algorithm: str) -> str:
    return ALGORITHMS[algorithm].explainer if algorithm in ALGORITHMS else "sampled"


def shap_values(bundle, algorithm: str, frame: pd.DataFrame, background: pd.DataFrame, seed: int = 0):
    """Return (values[row, feature, class], base[class], output space, explainer name)."""
    import shap

    kind, k = method_for(algorithm), len(bundle.classes)
    if kind in ("tree", "linear"):
        x = bundle.pipeline.transform_frame(frame)
        if kind == "tree":
            explainer = shap.TreeExplainer(bundle.estimator)
            name = "TreeExplainer (path dependent)"
            values = explainer.shap_values(x, check_additivity=False)
        else:
            explainer = shap.LinearExplainer(bundle.estimator, bundle.pipeline.transform_frame(background))
            name, values = "LinearExplainer", explainer.shap_values(x)
        values, base = np.asarray(values, dtype=np.float64), np.atleast_1d(np.asarray(explainer.expected_value, dtype=np.float64))
        if values.ndim == 2:  # Binary margins describe the second class; the first is its mirror image.
            values, base = np.stack([-values, values], axis=2), np.array([-base[-1], base[-1]])
        space = "probability" if algorithm in ("random_forest", "extra_trees") else "log-odds margin"
        return values, base, space, name
    # Models without a specialised explainer are sampled through their complete prediction function.
    predict = lambda raw: bundle.predict_proba(pd.DataFrame(raw, columns=bundle.features))  # noqa: E731
    masker = shap.maskers.Independent(filled(bundle, background).to_numpy(), max_samples=min(50, len(background)))
    explainer = shap.PermutationExplainer(predict, masker, seed=seed)
    result = explainer(filled(bundle, frame).to_numpy(), max_evals=4 * len(bundle.features) + 2, silent=True)
    values = np.asarray(result.values, dtype=np.float64).reshape(len(frame), len(bundle.features), k)
    return values, np.asarray(result.base_values, dtype=np.float64).reshape(len(frame), k)[0], "calibrated probability", "PermutationExplainer"


def shap_local(bundle, algorithm: str, row: pd.DataFrame, background: pd.DataFrame, top: int) -> dict:
    values, base, space, name = shap_values(bundle, algorithm, row, background)
    proba, used = bundle.predict_proba(row)[0], filled(bundle, row).iloc[0]
    order = np.argsort(-proba)
    return {
        "explainer": name, "output_space": space,
        "classes": [
            {
                "class": bundle.classes[c], "probability": round(float(proba[c]), 6),
                "base_value": round(float(base[c]), 6), "model_output": round(float(base[c] + values[0, :, c].sum()), 6),
                "contributions": [
                    {"feature": bundle.features[f], "value": float(used.iloc[f]), "contribution": round(float(values[0, f, c]), 6)}
                    for f in np.argsort(-np.abs(values[0, :, c]))[:top]
                ],
            }
            for c in order
        ],
        "caution": CAUTION,
    }


def shap_global(bundle, algorithm: str, sample: pd.DataFrame, background: pd.DataFrame) -> dict:
    values, _, space, name = shap_values(bundle, algorithm, sample, background)
    by_class = np.abs(values).mean(axis=0)
    overall = by_class.mean(axis=1)
    return {
        "explainer": name, "output_space": space, "rows": len(sample),
        "overall": [{"feature": bundle.features[i], "mean_abs_shap": round(float(overall[i]), 6)} for i in np.argsort(-overall)],
        "per_class": {
            c: [{"feature": bundle.features[i], "mean_abs_shap": round(float(by_class[i, j]), 6)} for i in np.argsort(-by_class[:, j])[:20]]
            for j, c in enumerate(bundle.classes)
        },
        "caution": CAUTION,
    }


def lime_local(bundle, row: pd.DataFrame, reference: pd.DataFrame, top: int, seed: int) -> dict:
    from lime.lime_tabular import LimeTabularExplainer

    def predict(raw):
        # LIME draws from training statistics, which can produce impossible negative sizes.
        return bundle.predict_proba(pd.DataFrame(raw, columns=bundle.features))

    used = filled(bundle, row)
    proba = bundle.predict_proba(row)[0]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        explainer = LimeTabularExplainer(filled(bundle, reference).to_numpy(), feature_names=bundle.features,
                                         class_names=bundle.classes, discretize_continuous=True, random_state=seed)
        labels = np.argsort(-proba)[:2].tolist()
        result = explainer.explain_instance(used.iloc[0].to_numpy(), predict, labels=labels, num_features=top, num_samples=LIME_SAMPLES)
    score = result.score
    return {
        "explainer": "LimeTabularExplainer", "samples": LIME_SAMPLES, "output_space": "calibrated probability",
        "classes": [
            {
                "class": bundle.classes[c], "probability": round(float(proba[c]), 6),
                "fidelity_r2": round(float(score[c] if isinstance(score, dict) else score), 4),
                "contributions": [
                    {"feature": bundle.features[f], "condition": text, "value": float(used.iloc[0, f]), "contribution": round(float(w), 6)}
                    for (f, w), (text, _) in zip(result.local_exp[c], result.as_list(label=c))
                ],
            }
            for c in labels
        ],
        "caution": CAUTION + " A low fidelity means the local linear model fits poorly here.",
    }


def permutation_importance(bundle, frame: pd.DataFrame, y: np.ndarray, repeats: int, seed: int, progress=None) -> dict:
    """Drop in macro-F1 when one column is shuffled. Correlated features share, and so hide, importance."""
    rng, k = np.random.default_rng(seed), len(bundle.classes)

    def score(data: pd.DataFrame) -> float:
        predicted = bundle.predict_proba(data).argmax(1)
        return metrics.from_confusion(metrics.confusion(y, predicted, k), bundle.classes)["macro_f1"]

    base, rows = score(frame), []
    for number, name in enumerate(bundle.features, 1):
        drops = []
        for _ in range(repeats):
            shuffled = frame.copy()
            shuffled[name] = rng.permutation(frame[name].to_numpy())
            drops.append(base - score(shuffled))
        rows.append({"feature": name, "macro_f1_drop": round(float(np.mean(drops)), 6), "std": round(float(np.std(drops)), 6)})
        if progress:
            progress(number, len(bundle.features), "Permutation importance")
    return {"rows": len(frame), "repeats": repeats, "baseline_macro_f1": base,
            "features": sorted(rows, key=lambda r: -r["macro_f1_drop"]), "caution": CAUTION}


def interactions(bundle, algorithm: str, sample: pd.DataFrame, top: int = 25) -> dict:
    """Mean absolute SHAP interaction values. XGBoost computes them exactly; other models do not offer this."""
    if algorithm != "xgboost":
        raise AppError("not_supported", "Feature interactions are available for XGBoost models only.", 422)
    from xgboost import DMatrix

    x = bundle.pipeline.transform_frame(sample)
    raw = np.abs(bundle.estimator.get_booster().predict(DMatrix(x), pred_interactions=True))
    mean = raw.reshape(-1, *raw.shape[-2:]).mean(axis=0)[:-1, :-1]
    pairs = [(mean[i, j] * 2, i, j) for i in range(len(mean)) for j in range(i)]
    return {
        "rows": len(sample), "output_space": "log-odds margin",
        "pairs": [{"features": [bundle.features[i], bundle.features[j]], "mean_abs_interaction": round(float(v), 6)}
                  for v, i, j in sorted(pairs, reverse=True)[:top]],
        "main_effects": [{"feature": bundle.features[i], "mean_abs_effect": round(float(mean[i, i]), 6)}
                         for i in np.argsort(-np.diag(mean))[:top]],
        "caution": CAUTION,
    }


def disagreement(names: list[str], probabilities: list[np.ndarray], classes: list[str], examples: int = 20) -> dict:
    """How often models choose different classes for the same rows."""
    votes = np.stack([p.argmax(1) for p in probabilities])
    n, rows = len(names), votes.shape[1]
    agreement = [[round(float((votes[i] == votes[j]).mean()), 6) for j in range(n)] for i in range(n)]
    counts = np.stack([(votes == c).sum(0) for c in range(len(classes))])
    share = counts.max(0) / n
    split = np.flatnonzero(share < 1)
    return {
        "models": names, "rows": rows, "pairwise_agreement": agreement,
        "unanimous_share": round(float((share == 1).mean()), 6),
        "examples": [
            {"row": int(r), "majority_share": round(float(share[r]), 4),
             "votes": {m: {"class": classes[votes[i, r]], "confidence": round(float(probabilities[i][r].max()), 4)} for i, m in enumerate(names)}}
            for r in split[np.argsort(share[split], kind="stable")][:examples]
        ],
    }
