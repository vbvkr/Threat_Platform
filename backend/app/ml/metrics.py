"""Evaluation with explicit definitions (see DEFINITIONS, which the API also returns)."""

import numpy as np

DEFINITIONS = {
    "precision": "TP / (TP + FP). Counted as 0 when the class was never predicted (see never_predicted).",
    "recall": "TP / (TP + FN). Null when the evaluated data has no rows of the class.",
    "f1": "Harmonic mean of precision and recall. Null when the class has no rows.",
    "macro_f1": "Unweighted mean over classes that have rows. The other macro values work the same way.",
    "weighted_f1": "Mean of per-class F1 weighted by support.",
    "macro_pr_auc": "Average precision of each class against the rest, averaged over classes with rows.",
    "fpr": "FP / (FP + TN) of one class against the rest.",
    "benign_false_positive_rate": "Share of benign rows predicted as any attack class.",
    "attack_detection_rate": "Share of attack rows not predicted as benign, whatever the predicted attack class.",
    "attack_precision": "Share of rows flagged as any attack that really are attacks.",
    "ece": "Expected calibration error over 15 equal-width confidence bins.",
    "reliable": "The class has at least 30 evaluated rows.",
    "novel_rows_only": "Excludes rows that equal a training row after rounding to 3 significant digits.",
    "natural_class_balance": "Rows weighted back to the label frequencies of the whole collection.",
}
MIN_RELIABLE_SUPPORT = 30
CURVE_POINTS = 150


def _ratio(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.divide(a, b, out=np.zeros(len(a)), where=b > 0)


def _r(value, digits: int = 6):
    return None if value is None or not np.isfinite(value) else round(float(value), digits)


def from_confusion(matrix: np.ndarray, classes: list[str]) -> dict:
    """Threshold metrics of a (possibly weighted) confusion matrix: rows are true, columns predicted."""
    tp = np.diag(matrix).astype(float)
    support, predicted, total = matrix.sum(1).astype(float), matrix.sum(0).astype(float), float(matrix.sum())
    precision, recall = _ratio(tp, predicted), _ratio(tp, support)
    f1 = _ratio(2 * precision * recall, precision + recall)
    fpr = _ratio(predicted - tp, total - support)
    present = support > 0
    return {
        "accuracy": _r(tp.sum() / total),
        "macro_precision": _r(precision[present].mean()),
        "macro_recall": _r(recall[present].mean()),
        "macro_f1": _r(f1[present].mean()),
        "weighted_f1": _r((f1 * support).sum() / total),
        "per_class": [
            {
                "class": name,
                "support": int(round(support[i])),
                "precision": _r(precision[i]) if present[i] else None,
                "recall": _r(recall[i]) if present[i] else None,
                "f1": _r(f1[i]) if present[i] else None,
                "fpr": _r(fpr[i]) if total > support[i] else None,
                "never_predicted": bool(predicted[i] == 0),
                "reliable": bool(support[i] >= MIN_RELIABLE_SUPPORT),
            }
            for i, name in enumerate(classes)
        ],
    }


def _rates(y: np.ndarray, predicted: np.ndarray, benign: int | None, weights: np.ndarray | None = None) -> dict:
    if benign is None:
        return {}
    w = np.ones(len(y)) if weights is None else weights
    truth, flagged = y != benign, predicted != benign
    mean = lambda mask: _r((w * flagged)[mask].sum() / w[mask].sum()) if mask.any() else None  # noqa: E731
    flagged_weight = (w * flagged).sum()
    return {
        "benign_false_positive_rate": mean(~truth),
        "attack_detection_rate": mean(truth),
        "attack_precision": _r((w * (flagged & truth)).sum() / flagged_weight) if flagged_weight else None,
    }


def confusion(y: np.ndarray, predicted: np.ndarray, k: int, weights: np.ndarray | None = None) -> np.ndarray:
    return np.bincount(y * k + predicted, weights=weights, minlength=k * k).reshape(k, k)


def calibration(y: np.ndarray, proba: np.ndarray, bins: int = 15) -> dict:
    confidence, correct = proba.max(1), proba.argmax(1) == y
    index = np.minimum((confidence * bins).astype(int), bins - 1)
    rows, ece = [], 0.0
    for b in range(bins):
        mask = index == b
        if mask.any():
            accuracy, mean = correct[mask].mean(), confidence[mask].mean()
            ece += mask.mean() * abs(accuracy - mean)
            rows.append({"from": _r(b / bins), "to": _r((b + 1) / bins), "rows": int(mask.sum()),
                         "mean_confidence": _r(mean), "accuracy": _r(accuracy)})
    log_loss = -np.log(np.clip(proba[np.arange(len(y)), y], 1e-12, 1)).mean()
    return {"ece": _r(ece), "log_loss": _r(log_loss), "bins": rows}


def pr_curves(y: np.ndarray, proba: np.ndarray, classes: list[str]) -> tuple[list[dict], float | None]:
    from sklearn.metrics import average_precision_score, precision_recall_curve

    curves, areas = [], []
    for i, name in enumerate(classes):
        truth = y == i
        if not truth.any() or truth.all():
            curves.append({"class": name, "average_precision": None, "precision": [], "recall": []})
            continue
        area = average_precision_score(truth, proba[:, i])
        areas.append(area)
        precision, recall, _ = precision_recall_curve(truth, proba[:, i])
        # Even steps in recall keep the shape with few points.
        keep = np.unique(np.searchsorted(-recall, -np.linspace(1, 0, CURVE_POINTS)).clip(0, len(recall) - 1))
        curves.append({"class": name, "average_precision": _r(area),
                       "precision": [_r(v, 4) for v in precision[keep]], "recall": [_r(v, 4) for v in recall[keep]]})
    return curves, (_r(np.mean(areas)) if areas else None)


def evaluate(
    y: np.ndarray,
    proba: np.ndarray,
    classes: list[str],
    benign_label: str,
    detailed: np.ndarray | None = None,
    near_duplicate: np.ndarray | None = None,
    natural_weights: np.ndarray | None = None,
) -> dict:
    """Metrics of one set of rows.

    detailed:        original label per row, for detection rates below the model's own granularity.
    near_duplicate:  rows nearly equal to a training row; results without them are added.
    natural_weights: row weights that restore the dataset's real class balance.
    """
    k, predicted = len(classes), proba.argmax(1)
    benign = classes.index(benign_label) if benign_label in classes else None
    matrix = confusion(y, predicted, k).astype(np.int64)
    curves, area = pr_curves(y, proba, classes)
    result = {
        "rows": len(y),
        **from_confusion(matrix, classes),
        "macro_pr_auc": area,
        **_rates(y, predicted, benign),
        "confusion_matrix": {"classes": classes, "rows_true_columns_predicted": matrix.tolist()},
        "pr_curves": curves,
        "calibration": calibration(y, proba),
    }
    result["not_evaluated"] = [c["class"] for c in result["per_class"] if c["support"] == 0]
    result["low_support"] = [c["class"] for c in result["per_class"] if 0 < c["support"] < MIN_RELIABLE_SUPPORT]
    if detailed is not None:
        result["per_label"] = [
            {
                "label": str(label),
                "support": int(mask.sum()),
                "reliable": bool(mask.sum() >= MIN_RELIABLE_SUPPORT),
                "correct_rate": _r((predicted == y)[mask].mean()),
                "flagged_as_attack_rate": _r((predicted != benign)[mask].mean()) if benign is not None else None,
            }
            for label in np.unique(detailed)
            for mask in (detailed == label,)
        ]
    keys = ("accuracy", "macro_precision", "macro_recall", "macro_f1", "weighted_f1")
    if near_duplicate is not None and (~near_duplicate).any():
        novel = ~near_duplicate
        part = from_confusion(confusion(y[novel], predicted[novel], k), classes)
        result["novel_rows_only"] = {"rows": int(novel.sum()), **{n: part[n] for n in keys},
                                     **_rates(y[novel], predicted[novel], benign)}
    if natural_weights is not None:
        part = from_confusion(confusion(y, predicted, k, natural_weights), classes)
        result["natural_class_balance"] = {**{n: part[n] for n in keys}, **_rates(y, predicted, benign, natural_weights)}
    return result
