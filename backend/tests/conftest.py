"""Shared fixtures. Each test module gets its own disposable PostgreSQL database."""

import io
import time

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from app.database.temporary import temporary_environment

BASE_URL = "http://127.0.0.1"

# TEST FIXTURE: hand-written values, not real network traffic.
FIXTURE_CSV = (
    "Duration,Packets,Rate,Service,Label\n"
    "10,1,0.5,http,Benign\n"
    "20,2,Infinity,dns,Benign\n"
    "30,,1.5,http,DoS\n"
    "30,,1.5,http,DoS\n"
    "40,4,-inf,,DDoS\n"
)


@pytest.fixture(scope="module")
def environment():
    with temporary_environment() as folder:
        yield folder


@pytest.fixture(scope="module")
def client(environment):
    from app.main import create_app

    with TestClient(create_app(), base_url=BASE_URL, raise_server_exceptions=False) as test_client:
        yield test_client


def wait_job(client, job_id: str, timeout: float = 60) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["status"] in ("completed", "failed", "cancelled"):
            return job
        time.sleep(0.1)
    raise AssertionError(f"Job did not finish: {job}")


def post_file(client, content, filename: str, **fields):
    if isinstance(content, str):
        content = content.encode()
    return client.post("/api/v1/datasets/uploads", files={"file": (filename, content)}, data=fields)


def upload_and_wait(client, content, filename: str, **fields) -> tuple[dict, dict]:
    response = post_file(client, content, filename, **fields)
    assert response.status_code == 202, response.text
    body = response.json()
    job = wait_job(client, body["job"]["id"])
    return client.get(f"/api/v1/datasets/{body['dataset']['id']}").json(), job


def parquet_bytes(table: pa.Table) -> bytes:
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    return buffer.getvalue()
