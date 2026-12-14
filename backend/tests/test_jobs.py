"""Job behaviour with the real manager and real worker subprocesses."""

import time
import uuid

import psutil
import pytest
from conftest import BASE_URL, post_file, upload_and_wait, wait_job
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.database.base import utcnow
from app.database.session import session_scope
from app.models import Job
from app.services.jobs import enqueue, get_job
from app.workers.manager import JobManager


@pytest.fixture(autouse=True)
def isolated(environment):
    """Every test starts its own manager in this module's disposable database."""


def start_app():
    from app.main import create_app

    return TestClient(create_app(), base_url=BASE_URL, raise_server_exceptions=False)


def read(job_id) -> Job:
    with session_scope() as session:
        return get_job(session, job_id)


def wait_until(condition, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := condition():
            return value
        time.sleep(0.02)
    raise AssertionError("Condition was not reached in time")


def queue_upload(content: str, monkeypatch) -> uuid.UUID:
    """Upload while no manager runs, so the job stays pending."""
    monkeypatch.setattr(get_settings(), "jobs_enabled", False)
    with start_app() as client:
        job_id = post_file(client, content, "queued.csv").json()["job"]["id"]
    monkeypatch.setattr(get_settings(), "jobs_enabled", True)
    return uuid.UUID(job_id)


def test_data_and_jobs_persist_across_restart(monkeypatch):
    job_id = queue_upload("a\n1\n2\n", monkeypatch)
    assert read(job_id).status == "pending"
    with start_app() as client:
        job = wait_job(client, str(job_id))
        assert job["status"] == "completed", job
        assert job["started_at"] and job["completed_at"] and job["attempts"] == 1
    with start_app() as client:
        dataset = client.get(f"/api/v1/datasets/{job['dataset_id']}").json()
        assert dataset["current"]["row_count"] == 2
        assert client.get(f"/api/v1/datasets/{job['dataset_id']}/profile").status_code == 200


def test_interrupted_job_is_restarted_once(monkeypatch):
    job_id = queue_upload("a\n3\n", monkeypatch)
    with session_scope() as session:
        # The state a crashed server leaves behind.
        job = get_job(session, job_id)
        job.status, job.attempts, job.run_token, job.started_at = "running", 1, uuid.uuid4(), utcnow()
    with start_app() as client:
        job = wait_job(client, str(job_id))
        assert (job["status"], job["attempts"]) == ("completed", 2)


def test_repeatedly_interrupted_job_fails(monkeypatch):
    job_id = queue_upload("a\n4\n", monkeypatch)
    with session_scope() as session:
        job = get_job(session, job_id)
        job.status, job.attempts, job.run_token = "running", 2, uuid.uuid4()
    with start_app() as client:
        job = wait_job(client, str(job_id))
        assert (job["status"], job["error_code"]) == ("failed", "interrupted")
        assert client.get(f"/api/v1/datasets/{job['dataset_id']}").json()["current"]["status"] == "failed"


def test_cancel_pending_job(monkeypatch):
    job_id = queue_upload("a\n5\n", monkeypatch)
    monkeypatch.setattr(get_settings(), "jobs_enabled", False)
    with start_app() as client:
        assert client.post(f"/api/v1/jobs/{job_id}/cancel").json()["status"] == "cancelled"
        assert client.post(f"/api/v1/jobs/{job_id}/cancel").status_code == 409


def test_cancel_running_job_then_profile_again():
    with start_app() as client:
        body = post_file(client, "a\n6\n", "cancel.csv").json()
        url = f"/api/v1/jobs/{body['job']['id']}"
        wait_until(lambda: client.get(url).json()["status"] == "running")
        assert client.post(f"{url}/cancel").json()["cancel_requested"] is True
        assert wait_job(client, body["job"]["id"])["status"] == "cancelled"
        dataset_url = f"/api/v1/datasets/{body['dataset']['id']}"
        assert client.get(dataset_url).json()["current"]["status"] == "pending"
        retry = client.post(f"{dataset_url}/profile").json()
        assert wait_job(client, retry["id"])["status"] == "completed"


def test_killed_worker_is_reported():
    with start_app() as client:
        job_id = post_file(client, "a\n7\n", "killed.csv").json()["job"]["id"]
        pid = wait_until(lambda: read(uuid.UUID(job_id)).pid)
        worker = psutil.Process(pid)
        for process in [*worker.children(recursive=True), worker]:
            process.kill()
        job = wait_job(client, job_id)
        assert (job["status"], job["error_code"]) == ("failed", "worker_crashed")


@pytest.mark.parametrize(
    ("limit", "value", "code"), [("job_timeout_seconds", 0, "timeout"), ("job_max_memory_mb", 1, "memory_limit")]
)
def test_resource_limits_stop_a_job(limit, value, code):
    with session_scope() as session:
        job_id = enqueue(session, "dataset_profile", {"dataset_version_id": str(uuid.uuid4())}).id
    manager = JobManager()
    manager.settings = manager.settings.model_copy(update={limit: value})
    manager.start()
    try:
        job = wait_until(lambda: (j := read(job_id)).completed_at and j)
        assert (job.status, job.error_code) == ("failed", code)
    finally:
        manager.stop()


def test_stopping_the_server_requeues_running_work():
    with start_app() as client:
        job_id = post_file(client, "a\n8\n", "stop.csv").json()["job"]["id"]
        wait_until(lambda: read(uuid.UUID(job_id)).pid)
    assert read(uuid.UUID(job_id)).status == "pending"
    with start_app() as client:
        assert wait_job(client, job_id)["status"] == "completed"


def test_second_manager_does_not_take_over():
    with start_app() as client:
        upload_and_wait(client, "a\n9\n", "lock.csv")
        second = JobManager()
        assert second._hold_lock() is False


def test_progress_is_null_when_it_cannot_be_measured():
    assert Job(progress_current=500, progress_total=None).progress_percent is None
    assert Job(progress_current=50, progress_total=200).progress_percent == 25.0
