import pyarrow as pa
import pytest
from conftest import FIXTURE_CSV, parquet_bytes, post_file, upload_and_wait, wait_job

from app.core import storage
from app.core.config import get_settings


def column(profile, name):
    return next(c for c in profile["columns"] if c["name"] == name)


def test_csv_upload_preview_and_exact_profile(client):
    dataset, job = upload_and_wait(client, FIXTURE_CSV, "fixture.csv", name="CSV fixture")
    assert job["status"] == "completed", job
    current = dataset["current"]
    assert (current["status"], current["row_count"], current["column_count"]) == ("ready", 5, 5)
    assert current["file"]["size_bytes"] == len(FIXTURE_CSV)

    preview = client.get(f"/api/v1/datasets/{dataset['id']}/preview", params={"offset": 1, "limit": 2}).json()
    assert preview["rows"][0] == {"Duration": 20, "Packets": 2, "Rate": "Infinity", "Service": "dns", "Label": "Benign"}
    assert preview["rows"][1]["Packets"] is None

    profile = client.get(f"/api/v1/datasets/{dataset['id']}/profile").json()["profile"]
    packets, rate = column(profile, "Packets"), column(profile, "Rate")
    assert (packets["type"], packets["missing"], packets["mean"]) == ("integer", 2, pytest.approx(7 / 3))
    assert (rate["positive_infinite"], rate["negative_infinite"], rate["max"]) == (1, 1, 1.5)
    assert profile["duplicates"]["redundant_rows"] == 1
    assert profile["labels"]["Label"]["distribution"] == [
        {"value": "Benign", "count": 2, "share": 0.4},
        {"value": "DoS", "count": 2, "share": 0.4},
        {"value": "DDoS", "count": 1, "share": 0.2},
    ]
    types = {c["name"]: c["type"] for c in client.get(f"/api/v1/datasets/{dataset['id']}/schema").json()["columns"]}
    assert types == {"Duration": "integer", "Packets": "integer", "Rate": "float", "Service": "string", "Label": "string"}


def test_parquet_upload_matches_source_statistics(client):
    table = pa.table({"a": list(range(1000)), "b": [float(i % 7) for i in range(1000)], "Label": ["x", "y"] * 500})
    dataset, job = upload_and_wait(client, parquet_bytes(table), "fixture.parquet")
    assert job["status"] == "completed", job
    profile = client.get(f"/api/v1/datasets/{dataset['id']}/profile").json()["profile"]
    a = column(profile, "a")
    assert (profile["row_count"], a["min"], a["max"], a["mean"]) == (1000, 0, 999, 499.5)
    assert a["std"] == pytest.approx(288.8194, abs=1e-3)
    assert profile["duplicates"]["redundant_rows"] == 0


def test_text_late_in_a_column_is_not_lost(client):
    """A type guessed from the first rows would fail or drop this value."""
    rows = "\n".join(str(i) for i in range(400_000))
    dataset, job = upload_and_wait(client, f"value\n{rows}\nnot-a-number\n", "late.csv")
    assert job["status"] == "completed", job
    assert client.get(f"/api/v1/datasets/{dataset['id']}/schema").json()["columns"][0]["type"] == "string"
    assert dataset["current"]["row_count"] == 400_001


def test_repeated_and_blank_column_names_are_kept(client):
    dataset, job = upload_and_wait(client, " A ,A,\n1,2,3\n", "names.csv")
    assert job["status"] == "completed", job
    names = [c["name"] for c in client.get(f"/api/v1/datasets/{dataset['id']}/schema").json()["columns"]]
    assert names == ["A", "A.1", "column_3"]


@pytest.mark.parametrize(
    ("filename", "content", "status", "code"),
    [
        ("notes.txt", b"hello", 415, "unsupported_format"),
        ("empty.csv", b"", 422, "empty_file"),
        ("header.csv", b"a,b\n", 422, "empty_file"),
        ("binary.csv", b"a,b\n1,\x00\n", 422, "invalid_csv"),
        ("latin.csv", "café,b\n1,2\n".encode("latin-1"), 422, "invalid_encoding"),
        ("fake.parquet", b"this is not parquet at all", 422, "invalid_parquet"),
        ("truncated.parquet", b"PAR1" + b"\x00" * 40 + b"PAR1", 422, "invalid_parquet"),
        ("wide.csv", ",".join(f"c{i}" for i in range(600)).encode() + b"\n" + b"1," * 599 + b"1\n", 413, "too_many_columns"),
    ],
    ids=["extension", "empty", "header-only", "binary", "encoding", "not-parquet", "corrupt-parquet", "too-wide"],
)
def test_invalid_files_are_rejected_and_not_stored(client, filename, content, status, code):
    before = client.get("/api/v1/datasets").json()["total"]
    response = post_file(client, content, filename)
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    assert client.get("/api/v1/datasets").json()["total"] == before
    assert list(storage.area_root("tmp").iterdir()) == []


def test_nested_parquet_is_rejected(client):
    response = post_file(client, parquet_bytes(pa.table({"a": [[1], [2]]})), "nested.parquet")
    assert response.json()["error"]["code"] == "nested_columns"


def test_damage_found_during_processing_fails_the_job(client):
    body = "a,b\n" + "1,2\n" * 1000 + "1,2,3\n"
    dataset, job = upload_and_wait(client, body, "damaged.csv")
    assert (job["status"], job["error_code"]) == ("failed", "invalid_csv")
    assert dataset["current"]["status"] == "failed"
    response = client.get(f"/api/v1/datasets/{dataset['id']}/profile")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "not_profiled")


def test_unsafe_filename_stays_inside_storage(client):
    dataset, _ = upload_and_wait(client, "a\n1\n", "..\\..\\evil<>/../CON.csv")
    file = dataset["current"]["file"]
    assert file["original_filename"] == "_CON.csv"
    assert storage.resolve("uploads", file["relative_path"]).is_file()


def test_duplicate_upload_points_to_the_existing_dataset(client):
    first, _ = upload_and_wait(client, "a\n11\n", "one.csv")
    response = post_file(client, "a\n11\n", "two.csv")
    assert response.status_code == 409
    assert response.json()["error"]["details"]["dataset_id"] == first["id"]


def test_file_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    response = post_file(client, b"a\n" + b"1\n" * 700_000, "big.csv")
    assert (response.status_code, response.json()["error"]["code"]) == (413, "file_too_large")


def test_new_version_keeps_the_old_one(client):
    dataset, _ = upload_and_wait(client, "a\n21\n", "versions.csv")
    url = f"/api/v1/datasets/{dataset['id']}"
    response = client.post(f"{url}/versions", files={"file": ("versions.csv", b"a\n21\n22\n")})
    assert response.status_code == 202, response.text
    wait_job(client, response.json()["job"]["id"])
    assert [v["row_count"] for v in client.get(f"{url}/versions").json()] == [1, 2]
    assert client.get(f"{url}/preview", params={"version": 1}).json()["rows"] == [{"a": 21}]


def test_listing_filters_sorts_and_pages(client):
    for index in range(3):
        upload_and_wait(client, f"a\n{900 + index}\n", f"page-{index}.csv", name=f"paging_{index}")
    params = {"search": "paging_", "sort": "name", "order": "asc", "page_size": 2}
    first = client.get("/api/v1/datasets", params=params).json()
    second = client.get("/api/v1/datasets", params={**params, "page": 2}).json()
    assert [d["name"] for d in first["items"] + second["items"]] == ["paging_0", "paging_1", "paging_2"]
    assert (first["total"], first["pages"]) == (3, 2)
    # The underscore is literal text, not a wildcard.
    assert client.get("/api/v1/datasets", params={"search": "paging-"}).json()["total"] == 0
    assert client.get("/api/v1/datasets", params={"sort": "kind; DROP"}).json()["error"]["code"] == "invalid_sort"


def test_archive_restore_and_delete(client):
    dataset, _ = upload_and_wait(client, "a\n31\n", "remove.csv", name="remove me")
    url, path = f"/api/v1/datasets/{dataset['id']}", dataset["current"]["file"]["relative_path"]
    assert client.post(f"{url}/archive").json()["archived_at"]
    assert client.get("/api/v1/datasets", params={"search": "remove me"}).json()["total"] == 0
    assert client.get("/api/v1/datasets", params={"search": "remove me", "archived": True}).json()["total"] == 1
    assert client.post(f"{url}/restore").json()["archived_at"] is None
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404
    assert not storage.resolve("uploads", path).parent.exists()


def test_register_local_file_without_copying(client, environment):
    (environment / "datasets" / "local.csv").write_text("a,Label\n1,x\n2,y\n")
    response = client.post("/api/v1/datasets/register", json={"relative_path": "local.csv", "name": "Local"})
    job = wait_job(client, response.json()["id"])
    assert job["status"] == "completed", job
    assert wait_job(client, job["result"]["profile_job_id"])["status"] == "completed"
    dataset = client.get(f"/api/v1/datasets/{job['result']['dataset_id']}").json()
    assert (dataset["kind"], dataset["current"]["row_count"]) == ("registered", 2)
    # Original files can never be deleted through the API.
    assert client.delete(f"/api/v1/datasets/{dataset['id']}").status_code == 409


def test_register_cannot_leave_the_datasets_folder(client):
    response = client.post("/api/v1/datasets/register", json={"relative_path": "../../.env", "name": "x"})
    job = wait_job(client, response.json()["id"])
    assert (job["status"], job["error_code"]) == ("failed", "unsafe_path")
