from conftest import post_file, upload_and_wait, wait_job

COLUMNS = [
    {"name": "x", "data_type": "float", "unit": "seconds"},
    {"name": "y", "data_type": "integer"},
    {"name": "Label", "data_type": "string", "role": "label", "required": False},
]


def make_schema(client, name="flow", columns=COLUMNS):
    return client.post("/api/v1/feature-schemas", json={"name": name, "columns": columns})


def check(client, content, filename, schema_id):
    dataset, job = upload_and_wait(client, content, filename)
    assert job["status"] == "completed", job
    response = client.post(f"/api/v1/datasets/{dataset['id']}/compatibility", json={"feature_schema_id": schema_id})
    assert response.status_code == 200, response.text
    return response.json()


def test_schema_versions_are_immutable_and_ordered(client):
    first, same = make_schema(client, "versions"), make_schema(client, "versions")
    reordered = make_schema(client, "versions", [COLUMNS[1], COLUMNS[0], COLUMNS[2]])
    assert (first.status_code, same.status_code, reordered.status_code) == (201, 200, 201)
    assert first.json()["id"] == same.json()["id"]
    assert (first.json()["version"], reordered.json()["version"]) == (1, 2)
    assert [c["name"] for c in reordered.json()["columns"]] == ["y", "x", "Label"]


def test_compatible_dataset_reports_order_and_extras(client):
    schema = make_schema(client).json()
    result = check(client, "extra,y,x,Label\n9,1,0.5,a\n9,2,,b\n", "compatible.csv", schema["id"])
    report = result["report"]
    assert result["compatible"] is True
    assert report["ordering_matches"] is False
    assert report["unexpected_columns"] == ["extra"]
    assert {"code": "missing_values", "column": "x", "count": 1} in report["notes"]
    assert report["units"] == {**report["units"], "expected": {"x": "seconds"}, "verified": False}


def test_unrelated_dataset_is_profiled_but_incompatible(client):
    schema = make_schema(client).json()
    result = check(client, "city,y\nParis,two\nRome,three\n", "unrelated.csv", schema["id"])
    codes = {(e["code"], e["column"]) for e in result["report"]["errors"]}
    assert result["compatible"] is False
    assert codes == {("missing_column", "x"), ("wrong_type", "y")}


def test_similar_names_are_hints_not_matches(client):
    schema = make_schema(client, "hints", [{"name": "Flow Duration", "data_type": "float"}]).json()
    result = check(client, "flow_duration\n1\n2\n", "hint.csv", schema["id"])
    assert result["compatible"] is False
    assert result["report"]["errors"][0]["code"] == "missing_column"


def test_empty_required_column_is_incompatible(client):
    schema = make_schema(client, "no-values", [{"name": "q", "data_type": "float"}]).json()
    result = check(client, "q,z\n,1\n,2\n", "novalues.csv", schema["id"])
    assert result["report"]["errors"] == [{"code": "no_values", "column": "q"}]


def test_compatibility_needs_a_finished_profile(client):
    schema = make_schema(client).json()
    body = post_file(client, "a,b\n1,2\n1\n", "broken-compat.csv").json()
    wait_job(client, body["job"]["id"])
    url = f"/api/v1/datasets/{body['dataset']['id']}/compatibility"
    response = client.post(url, json={"feature_schema_id": schema["id"]})
    assert (response.status_code, response.json()["error"]["code"]) == (409, "not_profiled")


def test_split_job_registers_schema_and_protects_the_dataset(client):
    # TEST FIXTURE: 300 generated rows.
    rows = "\n".join(f"{i},{i * 7 % 101},{'Benign' if i % 3 else 'DoS'}" for i in range(300))
    dataset, _ = upload_and_wait(client, f"p,q,Label\n{rows}\n", "split.csv", name="Split fixture")
    url = f"/api/v1/datasets/{dataset['id']}"
    config = client.post(
        "/api/v1/preprocessing-configs", json={"name": "small", "config": {"target_rows": 200, "chunk_rows": 5}}
    ).json()
    job = wait_job(client, client.post(f"{url}/splits", json={"preprocessing_config_id": config["id"]}).json()["id"])
    assert job["status"] == "completed", job
    split = client.get(f"/api/v1/splits/{job['result']['split_id']}").json()
    schema = client.get(f"/api/v1/feature-schemas/{split['feature_schema_id']}").json()
    assert schema["name"] == "split-fixture-features"
    assert [c["name"] for c in schema["columns"]] == ["p", "q"]
    verification = client.post(f"/api/v1/splits/{split['id']}/verify").json()
    assert verification["valid"], verification

    repeat = wait_job(client, client.post(f"{url}/splits", json={"preprocessing_config_id": config["id"]}).json()["id"])
    assert repeat["result"] == {"split_id": split["id"], "created": False}
    response = client.delete(url)
    assert (response.status_code, response.json()["error"]["code"]) == (409, "dataset_in_use")


def test_split_without_labels_fails_clearly(client):
    dataset, _ = upload_and_wait(client, "p,q\n1,2\n3,4\n", "nolabel.csv")
    config = client.post("/api/v1/preprocessing-configs", json={"name": "default", "config": {}}).json()
    response = client.post(f"/api/v1/datasets/{dataset['id']}/splits", json={"preprocessing_config_id": config["id"]})
    job = wait_job(client, response.json()["id"])
    assert (job["status"], job["error_code"]) == ("failed", "labels_missing")
