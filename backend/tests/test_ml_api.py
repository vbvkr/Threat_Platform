"""The complete machine learning path through the API, real job subprocesses and PostgreSQL.

The "primary" dataset here is generated (see fixtures.py) and lives in a disposable database.
"""

import os
import stat
import uuid

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from conftest import upload_and_wait, wait_job
from fixtures import flow_rows

from app.core import storage
from app.data import cic
from app.data.preprocessing import PreprocessingConfig
from app.database.session import session_scope
from app.ml.artifacts import bundles
from app.models import ModelVersion, StoredFile
from app.services import datasets, jobs
from app.services.schema_registry import register_config

ML = "/api/v1/ml"
SMALL = {
    "xgboost": {"n_estimators": 15, "max_depth": 3}, "lightgbm": {"n_estimators": 15, "num_leaves": 7},
    "catboost": {"iterations": 15, "depth": 3}, "random_forest": {"n_estimators": 15, "max_depth": 6},
    "extra_trees": {"n_estimators": 15, "max_depth": 8}, "logistic_regression": {"max_iter": 100},
    "mlp": {"hidden_layers": [16], "epochs": 8, "batch_size": 64},
}


@pytest.fixture(scope="module")
def split(client, environment):
    """A profiled and split generated dataset registered as the primary one."""
    frame = flow_rows()
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), environment / "datasets" / "primary.parquet")
    with session_scope() as session:
        dataset, version, _ = datasets.register_local(session, "primary.parquet", "Generated", "primary")
        job_id = jobs.enqueue_profile(session, dataset, version).id
    assert wait_job(client, job_id)["status"] == "completed"
    with session_scope() as session:
        names = [c for c in frame.columns if c not in (cic.DETAILED_LABEL, cic.BROAD_LABEL)]
        config = PreprocessingConfig(class_column=cic.BROAD_LABEL, valid_ranges={n: cic.valid_range(n) for n in names},
                                     target_rows=None, chunk_rows=20)
        config_id = register_config(session, "generated", config)[0].id
    response = client.post(f"/api/v1/datasets/{dataset.id}/splits", json={"preprocessing_config_id": str(config_id)})
    job = wait_job(client, response.json()["id"])
    assert job["status"] == "completed", job
    return job["result"]["split_id"]


def run(client, path, body) -> dict:
    response = client.post(path, json=body)
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["job_id"], 180)
    assert job["status"] == "completed", job
    return client.get(f"{ML}/training-runs/{response.json()['id']}").json()


def train(client, split, algorithm="xgboost", **values) -> dict:
    return run(client, f"{ML}/training-runs", {"algorithm": algorithm, "split_id": split, "hyperparameters": SMALL[algorithm], **values})


def registered(client, model_id) -> dict:
    response = client.post(f"{ML}/models/{model_id}/register")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture(scope="module")
def trained(client, split):
    """One small registered model per primary algorithm."""
    runs = {a: train(client, split, a) for a in SMALL}
    for item in runs.values():
        registered(client, item["model_version_id"])
    return runs


@pytest.fixture(scope="module")
def active(client, trained):
    """The active flow classifier."""
    model_id = trained["xgboost"]["model_version_id"]
    response = client.post(f"{ML}/models/{model_id}/activate")
    assert response.status_code == 200, response.text
    return client.get(f"{ML}/models/{model_id}").json()


def example(model, row=0, seed=5) -> dict:
    values = flow_rows(seed).iloc[row]
    return {n: float(values[n]) for n in model["preprocessing"]["features"]}


def test_every_primary_algorithm_trains_and_is_recorded(client, trained):
    for algorithm, item in trained.items():
        validation = item["result"]["validation"]
        assert item["status"] == "completed" and item["config"]["hyperparameters"].items() >= SMALL[algorithm].items()
        assert 0.6 < validation["macro_f1"] <= 1, algorithm
        assert [c["class"] for c in validation["per_class"]] == ["Benign", "DDoS", "DoS", "Portscan"]
        assert len(validation["confusion_matrix"]["rows_true_columns_predicted"]) == 4
        assert validation["latency"]["single_row_median_ms"] > 0 and item["result"]["total"]["peak_memory_mb"] > 0
        model = client.get(f"{ML}/models/{item['model_version_id']}").json()
        assert model["artifact"]["size_bytes"] > 0 and len(model["artifact"]["sha256"]) == 64
        assert model["label_mapping"]["DoS-Hulk"] == "DoS"
        assert [e["subset"] for e in model["evaluations"]] == ["validation"]


def test_training_is_reproducible_and_versions_are_kept(client, split):
    first, second = (train(client, split, name="repeat") for _ in range(2))
    a, b = (client.get(f"{ML}/models/{r['model_version_id']}").json() for r in (first, second))
    assert (a["version"], b["version"]) == (1, 2)
    assert a["artifact"]["relative_path"] != b["artifact"]["relative_path"]
    assert first["result"]["validation"]["per_class"] == second["result"]["validation"]["per_class"]


def test_cross_validation_binary_target_and_metrics_only_runs(client, split):
    item = train(client, split, target="binary", save_model=False, validation={"strategy": "blocked_cv", "folds": 3})
    assert item["model_version_id"] is None
    assert len(item["result"]["cross_validation"]["folds"]) == 3
    assert [c["class"] for c in item["result"]["validation"]["per_class"]] == ["Attack", "Benign"]


def test_invalid_training_requests(client, split):
    bad = client.post(f"{ML}/training-runs", json={"algorithm": "xgboost", "split_id": split, "hyperparameters": {"max_depth": 500}})
    assert (bad.status_code, bad.json()["error"]["code"]) == (422, "validation_error")
    assert "max_depth" in bad.text
    missing = client.post(f"{ML}/training-runs", json={"algorithm": "xgboost", "split_id": str(uuid.uuid4())})
    assert missing.status_code == 404
    checked = client.post(f"{ML}/training-runs/validate", json={"algorithm": "mlp", "split_id": split})
    assert checked.json()["transform"] == "log_standard" and checked.json()["hyperparameters"]["epochs"]


def test_only_primary_splits_can_train(client):
    rows = "\n".join(f"{i},{i * 7 % 101},{'Benign' if i % 3 else 'DoS'}" for i in range(300))
    dataset, _ = upload_and_wait(client, f"p,q,Label\n{rows}\n", "other.csv")
    config = client.post("/api/v1/preprocessing-configs", json={"name": "other", "config": {"target_rows": 200, "chunk_rows": 5}}).json()
    job = wait_job(client, client.post(f"/api/v1/datasets/{dataset['id']}/splits", json={"preprocessing_config_id": config["id"]}).json()["id"])
    response = client.post(f"{ML}/training-runs", json={"algorithm": "xgboost", "split_id": job["result"]["split_id"]})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "not_primary")


def test_training_can_be_cancelled_and_logged(client, split):
    body = {"algorithm": "xgboost", "split_id": split, "hyperparameters": {"n_estimators": 1500, "max_depth": 14}}
    item = client.post(f"{ML}/training-runs", json=body).json()
    assert client.post(f"{ML}/training-runs/{item['id']}/cancel").status_code == 200
    assert wait_job(client, item["job_id"])["status"] == "cancelled"
    assert client.get(f"{ML}/training-runs/{item['id']}").json()["model_version_id"] is None


def test_the_test_set_can_be_scored_once(client, trained):
    model_id = trained["lightgbm"]["model_version_id"]
    job = wait_job(client, client.post(f"{ML}/models/{model_id}/test-evaluation").json()["id"])
    assert job["status"] == "completed", job
    again = client.post(f"{ML}/models/{model_id}/test-evaluation")
    assert (again.status_code, again.json()["error"]["code"]) == (409, "already_evaluated")
    found = client.get(f"{ML}/models/{model_id}/evaluations", params={"subset": "test"}).json()
    assert found[0]["metrics"]["novel_rows_only"] and found[0]["metrics"]["natural_class_balance"]


def test_comparison_contains_only_comparable_models(client, trained, split):
    result = client.get(f"{ML}/comparison", params={"split_id": split, "subset": "validation"}).json()
    assert {m["algorithm"] for m in result["models"]} == set(SMALL)
    scores = [m["macro_f1"] for m in result["models"]]
    assert scores == sorted(scores, reverse=True)


def test_activation_and_rollback(client, trained, split):
    first, second = trained["random_forest"]["model_version_id"], trained["extra_trees"]["model_version_id"]
    candidate = train(client, split, name="never-registered")["model_version_id"]
    refused = client.post(f"{ML}/models/{candidate}/activate")
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "not_registered")
    for model_id in (first, second):
        assert client.post(f"{ML}/models/{model_id}/activate").json()["slot"] == "flow-classifier"
    assert client.get(f"{ML}/models/{first}").json()["deployment_status"] == "retired"
    back = client.post(f"{ML}/deployments/flow-classifier/rollback").json()
    assert (back["model"]["id"], back["action"]) == (first, "rollback")
    assert client.get(f"{ML}/deployments").json()["flow-classifier"]["model"]["id"] == first
    history = client.get(f"{ML}/deployments/flow-classifier/history").json()
    assert sum(d["deactivated_at"] is None for d in history) == 1 and len(history) >= 3


def test_rollback_without_history_is_refused(client, trained):
    response = client.post(f"{ML}/deployments/capture-anomaly/rollback")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "nothing_to_roll_back")
    assert client.post(f"{ML}/deployments/unknown/rollback").status_code == 422


def test_modified_artifacts_are_never_loaded(client, split):
    model_id = train(client, split, name="tampered")["model_version_id"]
    with session_scope() as session:
        file = session.get(StoredFile, session.get(ModelVersion, uuid.UUID(model_id)).artifact_file_id)
        path = storage.resolve(file.area, file.relative_path)
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    path.write_bytes(path.read_bytes() + b"x")
    bundles.clear()
    response = client.post(f"{ML}/models/{model_id}/register")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "artifact_modified")


def test_single_prediction_ignores_order_and_reports_imputation(client, active):
    values = example(active)
    shuffled = dict(reversed(values.items())) | {"not a feature": 1.0}
    first = client.post("/api/v1/inference/single", json={"features": values}).json()["predictions"][0]
    second = client.post("/api/v1/inference/single", json={"features": shuffled}).json()["predictions"][0]
    assert first["probabilities"] == second["probabilities"]
    assert sum(first["probabilities"].values()) == pytest.approx(1, abs=1e-4)
    assert first["confidence"] == pytest.approx(max(first["probabilities"].values()), abs=1e-5)
    name = next(iter(values))
    partial = client.post("/api/v1/inference/single", json={"features": values | {name: None}}).json()["predictions"][0]
    assert partial["imputed_features"] == [name]
    del values[name]
    refused = client.post("/api/v1/inference/single", json={"features": values})
    assert (refused.status_code, refused.json()["error"]["details"]["missing"]) == (422, [name])


def predict_file(client, content, filename, **options) -> dict:
    dataset, job = upload_and_wait(client, content, filename)
    assert job["status"] == "completed", job
    response = client.post("/api/v1/inference/datasets", json={"dataset_id": dataset["id"], **options})
    assert response.status_code == 202, response.text
    finished = wait_job(client, response.json()["job_id"])
    assert finished["status"] == "completed", finished
    return client.get(f"/api/v1/inference/runs/{response.json()['id']}").json()


def test_csv_inference_with_new_labels(client, active):
    frame = flow_rows(seed=99, scale=0.2)
    result = predict_file(client, frame[frame.columns[::-1]].to_csv(index=False), "labelled.csv")
    evaluation = result["summary"]["evaluation"]
    assert result["row_count"] == len(frame) and evaluation["independence"] == "external_labelled"
    assert evaluation["overlap"]["train"] == 0
    stored = client.get(f"{ML}/models/{active['id']}/evaluations", params={"subset": "dataset"}).json()
    assert any(e["id"] == evaluation["evaluation_id"] for e in stored)
    rows = client.get(f"/api/v1/inference/runs/{result['id']}/rows", params={"limit": 5}).json()
    assert rows["total"] == len(frame) and set(rows["rows"][0]) > {"predicted", "confidence", "p_Benign"}
    page = client.get(f"/api/v1/inference/runs/{result['id']}/predictions", params={"order": "asc"}).json()
    assert [p["predicted"] for p in page["items"][:5]] == [r["predicted"] for r in rows["rows"]]
    assert client.get(f"/api/v1/inference/runs/{result['id']}/download").content[:4] == b"PAR1"
    text = client.get(f"/api/v1/inference/runs/{result['id']}/download", params={"format": "csv"}).content.decode("utf-8-sig")
    assert text.splitlines()[0].split(",")[:2] == ["row", "predicted"] and len(text.splitlines()) == result["row_count"] + 1


def test_training_rows_in_an_upload_are_recognised(client, active):
    result = predict_file(client, flow_rows().iloc[:200].to_csv(index=False), "copied.csv")
    evaluation = result["summary"]["evaluation"]
    assert evaluation["independence"] == "demonstration" and evaluation["overlap"]["train"] > 100


def test_unlabelled_parquet_gets_predictions_but_no_accuracy(client, active):
    frame = flow_rows(seed=7, scale=0.05).drop(columns=[cic.DETAILED_LABEL, cic.BROAD_LABEL])
    sink = pa.BufferOutputStream()
    pq.write_table(pa.Table.from_pandas(frame, preserve_index=False), sink)
    result = predict_file(client, sink.getvalue().to_pybytes(), "plain.parquet")
    assert result["summary"]["evaluation"] is None
    assert sum(result["summary"]["predicted_classes"].values()) == len(frame)


def test_rows_beyond_the_stored_limit_can_be_saved_later(client, active, monkeypatch):
    monkeypatch.setenv("TP_STORED_PREDICTIONS_PER_RUN", "10")  # Inherited by the job subprocess.
    frame = flow_rows(seed=8, scale=0.05)
    result = predict_file(client, frame.to_csv(index=False), "limited.csv")
    assert (result["stored_rows"], result["row_count"]) == (10, len(frame))
    saved = client.post(f"/api/v1/inference/runs/{result['id']}/rows/30").json()
    expected = client.get(f"/api/v1/inference/runs/{result['id']}/rows", params={"offset": 30, "limit": 1}).json()["rows"][0]
    assert saved["predicted"] == expected["predicted"] and saved["confidence"] == pytest.approx(expected["confidence"], abs=1e-5)
    assert client.post(f"/api/v1/inference/runs/{result['id']}/rows/99999").status_code == 404


def test_incompatible_files_are_refused(client, active):
    dataset, _ = upload_and_wait(client, "a,b\n1,2\n3,4\n", "unrelated-ml.csv")
    response = client.post("/api/v1/inference/datasets", json={"dataset_id": dataset["id"]})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "incompatible_schema")
    assert len(response.json()["error"]["details"]["missing_columns"]) > 40


@pytest.mark.parametrize("algorithm", list(SMALL))
def test_shap_and_lime_explain_real_predictions(client, trained, algorithm):
    model = client.get(f"{ML}/models/{trained[algorithm]['model_version_id']}").json()
    body = {"features": example(model, 950), "model_version_id": model["id"]}
    prediction = client.post("/api/v1/inference/single", json=body).json()["predictions"][0]
    request = {"prediction_id": prediction["id"], "method": "shap", "top": 60}
    result = client.post("/api/v1/explanations/predictions", json=request).json()
    assert (result["prediction_id"], result["model_version_id"]) == (prediction["id"], model["id"])
    assert result["feature_schema_id"] == model["feature_schema_id"]
    top = result["result"]["classes"][0]
    assert top["class"] == prediction["predicted"]
    # With every feature listed, the contributions must add up to the model output.
    assert top["base_value"] + sum(c["contribution"] for c in top["contributions"]) == pytest.approx(top["model_output"], abs=1e-3)
    if result["result"]["output_space"] == "calibrated probability":
        assert top["model_output"] == pytest.approx(top["probability"], abs=1e-3)
    used = {c["feature"]: c["value"] for c in top["contributions"]}
    assert used["Flow Duration"] == pytest.approx(body["features"]["Flow Duration"])
    assert client.post("/api/v1/explanations/predictions", json=request).json()["id"] == result["id"]

    lime = client.post("/api/v1/explanations/predictions", json={"prediction_id": prediction["id"], "method": "lime", "top": 5})
    assert lime.status_code == 201, lime.text
    assert len(lime.json()["result"]["classes"][0]["contributions"]) == 5


@pytest.mark.parametrize("algorithm", list(SMALL))
def test_shap_reproduces_the_models_own_output(client, trained, algorithm):
    """Base value plus contributions, compared with probabilities from the model itself."""
    from app.ml.explain import shap_values

    with session_scope() as session:
        bundle = bundles.get(session.get(ModelVersion, uuid.UUID(trained[algorithm]["model_version_id"])))
    frame = flow_rows(seed=3).iloc[::150]
    values, base, space, _ = shap_values(bundle, algorithm, frame, frame)
    output = base + values.sum(1)
    if space == "log-odds margin":
        output = np.exp(output - output.max(1, keepdims=True))
        output /= output.sum(1, keepdims=True)
    calibrated = space == "calibrated probability"
    expected = bundle.predict_proba(frame) if calibrated else bundle.proba_matrix(bundle.pipeline.transform_frame(frame))
    assert output == pytest.approx(expected, abs=1e-3)


@pytest.mark.parametrize("method", ["shap_global", "permutation", "interactions", "disagreement"])
def test_model_explanations(client, trained, method):
    body = {"model_version_id": trained["xgboost"]["model_version_id"], "method": method}
    job = wait_job(client, client.post("/api/v1/explanations/models", json=body).json()["id"], 120)
    assert job["status"] == "completed", job
    result = client.get(f"/api/v1/explanations/{job['result']['explanation_id']}").json()["result"]
    assert result[{"shap_global": "overall", "permutation": "features", "interactions": "pairs", "disagreement": "pairwise_agreement"}[method]]


def test_disagreement_for_one_prediction(client, trained, active):
    prediction = client.post("/api/v1/inference/single", json={"features": example(active)}).json()["predictions"][0]
    result = client.get(f"/api/v1/inference/predictions/{prediction['id']}/disagreement").json()
    assert {m["name"] for m in result["models"]} >= {"xgboost-class-full", "mlp-class-full"}


def test_ensembles(client, trained):
    members = [trained[a]["model_version_id"] for a in ("xgboost", "lightgbm", "logistic_regression")]
    for method in ("soft_voting", "weighted_voting", "stacking"):
        item = run(client, f"{ML}/ensembles", {"name": f"test-{method.replace('_', '-')}", "method": method, "member_ids": members})
        details = item["result"]["ensemble"]
        assert len(details["improvement"]["confidence_interval_95"]) == 2
        assert item["result"]["validation"]["macro_f1"] > 0.6
    model = registered(client, item["model_version_id"])
    body = {"features": example(model), "model_version_id": model["id"]}
    prediction = client.post("/api/v1/inference/single", json=body).json()["predictions"][0]
    shap = client.post("/api/v1/explanations/predictions", json={"prediction_id": prediction["id"]}).json()
    assert shap["result"]["explainer"] == "PermutationExplainer"
    repeated = client.post(f"{ML}/ensembles", json={"name": "x", "method": "stacking", "member_ids": [members[0]] * 2})
    assert repeated.status_code == 422


def test_feedback_and_performance(client, active):
    prediction = client.post("/api/v1/inference/single", json={"features": example(active)}).json()["predictions"][0]
    url = f"/api/v1/inference/predictions/{prediction['id']}/feedback"
    assert client.post(url, json={"verdict": "false_positive", "note": "Backup job"}).status_code == 201
    assert client.post(url, json={"verdict": "wrong"}).status_code == 422
    result = client.get(f"/api/v1/performance/models/{active['id']}").json()
    assert result["analyst_feedback"]["counts"] == {"false_positive": 1}
    assert sum(result["prediction_distribution"].values()) == result["rows"] == sum(result["confidence_distribution"]["counts"])
    assert result["drift_detection"] is None


@pytest.mark.parametrize("algorithm", ["isolation_forest", "local_outlier_factor", "one_class_svm"])
def test_anomaly_detectors(client, split, active, algorithm):
    body = {"algorithm": algorithm, "split_id": split, "reference_rows": 400, "n_estimators": 50, "target_false_positive_rate": 0.05}
    item = run(client, "/api/v1/anomalies/detectors", body)
    validation = item["result"]["validation"]
    assert validation["roc_auc"] > 0.6 and validation["benign_false_positive_rate"] == pytest.approx(0.05, abs=0.02)
    model = registered(client, item["model_version_id"])
    assert client.post(f"{ML}/models/{model['id']}/activate").json()["slot"] == "flow-anomaly"

    extreme = {n: v * 1e4 for n, v in example(active).items()} | {"Flow Duration": 5e6, "Init Fwd Win Bytes": 10.0}
    run_ = client.post("/api/v1/inference/single", json={"features": extreme, "anomaly": True}).json()
    found = client.get("/api/v1/anomalies", params={"run_id": run_["run"]["id"], "flagged": "true"}).json()["items"]
    assert len(found) == 1 and found[0]["prediction_id"] == run_["predictions"][0]["id"]
    assert found[0]["score"] > found[0]["threshold"] and found[0]["observations"]
    comparison = client.get(f"/api/v1/anomalies/{found[0]['id']}/comparison").json()
    assert any(f["position"] == "above p99" for f in comparison["features"])


def test_detectors_are_not_classifiers(client, split, active):
    body = {"algorithm": "isolation_forest", "split_id": split, "reference_rows": 200, "n_estimators": 10, "name": "not-a-classifier"}
    model_id = registered(client, run(client, "/api/v1/anomalies/detectors", body)["model_version_id"])["id"]
    response = client.post("/api/v1/inference/single", json={"features": example(active), "model_version_id": model_id})
    assert (response.status_code, response.json()["error"]["code"]) == (422, "not_a_classifier")


def test_inference_never_starts_training(client, active):
    before = client.get(f"{ML}/training-runs").json()["total"]
    client.post("/api/v1/inference/batch", json={"records": [example(active, i) for i in range(20)]})
    assert client.get(f"{ML}/training-runs").json()["total"] == before
    assert np.isfinite(before)
