"""Metrics, configuration rules and data handling, without a database."""

import uuid

import numpy as np
import pandas as pd
import pytest
from fixtures import flow_rows
from pydantic import ValidationError
from sklearn import metrics as sk

from app.ml import data, metrics, training
from app.ml.algorithms import ALGORITHMS, catalogue
from app.ml.anomaly import AnomalyConfig
from app.ml.features import BY_NAME, CAPTURE_FEATURES, measure_evidence
from app.ml.pipeline import apply_temperature
from app.services.inference import encode_truth, records_frame

SPLIT = uuid.uuid4()


def config(**values):
    return training.TrainingConfig(**{"algorithm": "xgboost", "split_id": SPLIT, **values})


def test_metrics_agree_with_scikit_learn():
    rng = np.random.default_rng(0)
    y, proba = rng.integers(0, 4, 2000), rng.dirichlet(np.ones(4), 2000)
    proba[np.arange(2000), y] += 0.5
    proba /= proba.sum(1, keepdims=True)
    predicted, classes = proba.argmax(1), ["a", "Benign", "c", "d"]
    result = metrics.evaluate(y, proba, classes, "Benign")
    p, r, f, s = sk.precision_recall_fscore_support(y, predicted)
    assert result["accuracy"] == pytest.approx(sk.accuracy_score(y, predicted), abs=1e-6)
    assert result["macro_f1"] == pytest.approx(f.mean(), abs=1e-6)
    assert result["weighted_f1"] == pytest.approx(sk.f1_score(y, predicted, average="weighted"), abs=1e-6)
    assert [c["precision"] for c in result["per_class"]] == pytest.approx(p, abs=1e-6)
    assert [c["recall"] for c in result["per_class"]] == pytest.approx(r, abs=1e-6)
    assert [c["support"] for c in result["per_class"]] == s.tolist()
    assert result["confusion_matrix"]["rows_true_columns_predicted"] == sk.confusion_matrix(y, predicted).tolist()
    areas = [sk.average_precision_score(y == i, proba[:, i]) for i in range(4)]
    assert result["macro_pr_auc"] == pytest.approx(np.mean(areas), abs=1e-6)
    benign = y == 1
    assert result["benign_false_positive_rate"] == pytest.approx((predicted[benign] != 1).mean(), abs=1e-6)
    assert result["attack_detection_rate"] == pytest.approx((predicted[~benign] != 1).mean(), abs=1e-6)


def test_classes_without_rows_are_null_and_excluded_from_means():
    y, proba = np.array([0, 0, 1, 1]), np.array([[0.9, 0.1, 0], [0.8, 0.2, 0], [0.1, 0.9, 0], [0.7, 0.3, 0]])
    result = metrics.evaluate(y, proba, ["Benign", "x", "missing"], "Benign")
    absent = result["per_class"][2]
    assert (absent["recall"], absent["f1"], absent["support"], absent["never_predicted"]) == (None, None, 0, True)
    assert result["not_evaluated"] == ["missing"] and result["low_support"] == ["Benign", "x"]
    assert result["macro_recall"] == pytest.approx(0.75)


def test_natural_balance_changes_precision_but_not_the_false_positive_rate():
    y = np.array([0] * 100 + [1] * 100)
    predicted = np.array([1] * 10 + [0] * 90 + [1] * 100)
    proba = np.eye(2)[predicted]
    weights = np.where(y == 0, 10.0, 1.0)
    result = metrics.evaluate(y, proba, ["Benign", "x"], "Benign", natural_weights=weights)
    natural = result["natural_class_balance"]
    assert natural["benign_false_positive_rate"] == result["benign_false_positive_rate"] == 0.1
    assert result["attack_precision"] == pytest.approx(100 / 110, abs=1e-6)
    assert natural["attack_precision"] == pytest.approx(0.5)


def test_configuration_is_completed_and_validated():
    complete = config()
    assert complete.name == "xgboost-class-full" and complete.transform == "standard"
    assert complete.hyperparameters["n_estimators"] == ALGORITHMS["xgboost"].params().n_estimators
    assert config(algorithm="mlp").transform == "log_standard"
    # A stored configuration must validate to itself, as the worker reads it again.
    assert training.TrainingConfig.model_validate(complete.model_dump(mode="json")) == complete


@pytest.mark.parametrize("values", [
    {"algorithm": "eval"},
    {"hyperparameters": {"max_depth": 99}},
    {"hyperparameters": {"unknown": 1}},
    {"hyperparameters": {"n_estimators": "__import__('os').system('calc')"}},
    {"hyperparameters": {"learning_rate": float("nan")}},
    {"target": "port"},
    {"name": "../escape"},
    {"callbacks": ["x"]},
    {"algorithm": "mlp", "hyperparameters": {"hidden_layers": [10_000]}},
])
def test_unsafe_or_unsupported_configurations_are_rejected(values):
    with pytest.raises(ValidationError):
        config(**values)


def test_anomaly_configuration_limits():
    assert AnomalyConfig(algorithm="one_class_svm", split_id=SPLIT).reference_rows == 5_000
    with pytest.raises(ValidationError):
        AnomalyConfig(algorithm="one_class_svm", split_id=SPLIT, reference_rows=100_000)


def test_catalogue_covers_the_seven_primary_models():
    assert {a["key"] for a in catalogue() if a["primary"]} == {
        "xgboost", "lightgbm", "catboost", "random_forest", "extra_trees", "logistic_regression", "mlp"}


def test_class_weights():
    y = np.array([0] * 90 + [1] * 10)
    assert data.class_weights(y, "none") is None
    balanced, mild = data.class_weights(y, "balanced"), data.class_weights(y, "sqrt_balanced")
    assert balanced[-1] / balanced[0] == pytest.approx(9) and mild[-1] / mild[0] == pytest.approx(3)
    assert balanced.mean() == pytest.approx(1)


def test_subsample_is_reproducible_and_keeps_rare_labels():
    labels = np.array(["common"] * 10_000 + ["rare"] * 20)
    first, second = (data.subsample(labels, 1000, 3) for _ in range(2))
    assert np.array_equal(first, second) and len(np.unique(first)) == len(first)
    assert (labels[first] == "rare").sum() == 20


def test_cross_validation_keeps_neighbouring_rows_together():
    labels = np.array(["a"] * 1200 + ["b"] * 120)
    rows = np.arange(len(labels))
    covered = []
    for fit, held_out in data.block_folds(labels, rows, 100, 3, 0):
        assert not set(fit) & set(held_out) and set(labels[fit]) == {"a", "b"}
        covered += held_out.tolist()
        blocks_fit, blocks_out = ({int(r) // 100 for r in part if r < 1200} for part in (fit, held_out))
        assert not blocks_fit & blocks_out
    assert sorted(covered) == rows.tolist()


def test_temperature_never_changes_the_class():
    proba = np.random.default_rng(1).dirichlet(np.ones(5), 500)
    for temperature in (0.3, 1.0, 4.0):
        scaled = apply_temperature(proba, temperature)
        assert np.array_equal(scaled.argmax(1), proba.argmax(1)) and scaled.sum(1) == pytest.approx(1)


def test_records_follow_the_schema_order_and_never_invent_values():
    frame = records_frame([{"b": 2, "a": 1, "extra": 5}, {"a": None, "b": 3}], ["a", "b"])
    assert frame.columns.tolist() == ["a", "b"] and frame.iloc[0].tolist() == [1, 2]
    assert np.isnan(frame.iloc[1, 0])
    from app.core.errors import AppError

    for record, code in (({"a": 1}, "missing_features"), ({"a": 1, "b": True}, "not_numeric"), ({"a": None, "b": None}, "no_values")):
        with pytest.raises(AppError) as error:
            records_frame([record], ["a", "b"])
        assert error.value.code == code


def test_provided_labels_map_to_model_classes():
    detailed = {"Benign": "Benign", "DoS-Hulk": "DoS", "DDoS-Syn": "DDoS"}
    codes, unknown = encode_truth(np.array(["BENIGN", "dos-hulk", "DoS", "Worm"]), detailed, ["Benign", "DDoS", "DoS"], detailed)
    assert codes.tolist() == [0, 2, 2, -1] and unknown == {"Worm": 1}
    binary = {k: "Benign" if k == "Benign" else "Attack" for k in detailed}
    codes, _ = encode_truth(np.array(["Benign", "DoS", "DDoS-Syn"]), binary, ["Attack", "Benign"], detailed)
    assert codes.tolist() == [1, 0, 0]


def test_evidence_detects_a_wrong_definition():
    frame = flow_rows()
    frame["Subflow Bwd Bytes"] = frame["Bwd Packets Length Total"]
    evidence = measure_evidence(frame)
    assert evidence["Subflow Bwd Bytes"]["agreement"] == 1
    assert evidence["Flow Bytes/s"]["agreement"] < 0.1  # The generated rates are random on purpose.


def test_capture_feature_set_excludes_everything_unconfirmed():
    assert len(CAPTURE_FEATURES) == 36
    for name in ("SYN Flag Count", "Fwd Header Length", "Init Fwd Win Bytes", "Idle Max"):
        assert name in BY_NAME and name not in CAPTURE_FEATURES


@pytest.mark.dataset
def test_definitions_hold_in_the_real_dataset():
    from app.network.compatibility import primary_split
    from app.database.session import session_scope

    try:
        with session_scope() as session:
            info = data.load_split_info(session, primary_split(session))
    except Exception:
        pytest.skip("The CIC-IDS-Collection split is not available.")
    frame = pd.read_parquet(info.folder / "validation.parquet")
    evidence = measure_evidence(frame)
    weak = {n: e["agreement"] for n, e in evidence.items() if n in CAPTURE_FEATURES and e["agreement"] < 0.99}
    assert weak == {}
    assert evidence["SYN Flag Count"]["agreement"] < 0.2 and evidence["Fwd Seg Size Min"]["agreement"] < 0.95
