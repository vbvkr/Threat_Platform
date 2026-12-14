import uuid

import pytest
from conftest import post_file

from app.core import storage
from app.core.errors import AppError


def test_other_websites_cannot_change_data(client):
    files = {"file": ("x.csv", b"a\n1\n")}
    blocked = client.post("/api/v1/datasets/uploads", files=files, headers={"Origin": "http://evil.example"})
    assert (blocked.status_code, blocked.json()["error"]["code"]) == (403, "origin_not_allowed")
    for origin in ("http://localhost:3000", "http://127.0.0.1"):
        response = client.post(f"/api/v1/jobs/{uuid.uuid4()}/cancel", headers={"Origin": origin})
        assert response.status_code == 404


def test_cors_is_limited_to_configured_origins(client):
    allowed = client.get("/health", headers={"Origin": "http://localhost:3000"})
    denied = client.get("/health", headers={"Origin": "http://evil.example"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-origin" not in denied.headers


def test_unknown_host_names_are_refused(client):
    assert client.get("/health", headers={"Host": "attacker.example"}).status_code == 400


def test_oversized_body_is_refused_before_parsing(client):
    response = client.post("/api/v1/feature-schemas", content=b"{}", headers={"Content-Length": str(10**12)})
    assert (response.status_code, response.json()["error"]["code"]) == (413, "payload_too_large")


@pytest.mark.parametrize("path", ["../x", "a/../../x", "C:/Windows/win.ini", "/etc/passwd", "", ".", "a\x00b"])
def test_storage_refuses_paths_outside_the_area(environment, path):
    with pytest.raises(AppError):
        storage.resolve("uploads", path)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("..\\..\\a.csv", "a.csv"), ("NUL.csv", "_NUL.csv"), ("a:b|c.csv", "a_b_c.csv"), (None, "file"), ("...", "file")],
)
def test_filenames_are_sanitised(name, expected):
    assert storage.sanitise_filename(name) == expected


def test_errors_use_one_envelope_with_a_request_id(client):
    response = client.get(f"/api/v1/datasets/{uuid.uuid4()}")
    error = response.json()["error"]
    assert (response.status_code, error["code"]) == (404, "not_found")
    assert error["request_id"] == response.headers["X-Request-ID"]
    invalid = client.get("/api/v1/datasets", params={"page": 0})
    assert (invalid.status_code, invalid.json()["error"]["code"]) == (422, "validation_error")
    assert client.get("/api/v1/nothing").json()["error"]["code"] == "not_found"


def test_openapi_documents_the_api(client):
    document = client.get("/openapi.json").json()
    assert document["info"]["title"] == "ThreatPlatform API"
    assert {"/api/v1/datasets/uploads", "/api/v1/jobs/{job_id}", "/api/investigations"} <= set(document["paths"])


def test_uploaded_text_is_returned_as_data(client):
    content = "note\n=cmd|'/c calc'!A1\n<script>alert(1)</script>\n"
    dataset = post_file(client, content, "hostile.csv").json()["dataset"]
    rows = client.get(f"/api/v1/datasets/{dataset['id']}/preview").json()["rows"]
    assert rows[1]["note"] == "<script>alert(1)</script>"
