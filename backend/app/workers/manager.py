"""Local job manager: a thread in the API process that runs jobs in subprocesses.

PostgreSQL holds all state. An advisory lock guarantees a single manager per database,
so starting a second server never duplicates or interrupts running work.
"""

import logging
import os
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from typing import IO

import psutil
from sqlalchemy import Connection, select, text

from app.core import storage
from app.core.config import BACKEND_DIR, get_settings
from app.database.base import utcnow
from app.database.session import get_engine, session_scope
from app.models import Job
from app.services.jobs import finish, get_job

logger = logging.getLogger(__name__)
LOCK_KEY = 7_407_001
CANCEL_GRACE_SECONDS = 10


@dataclass
class Running:
    token: uuid.UUID
    process: subprocess.Popen
    log: IO
    started: float
    cancel_seen: float | None = None


class JobManager(threading.Thread):
    def __init__(self):
        super().__init__(name="job-manager", daemon=True)
        self.settings = get_settings()
        self.running: dict[uuid.UUID, Running] = {}
        self._stop_event = threading.Event()
        self._lock: Connection | None = None

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                if self._hold_lock():
                    self._supervise()
                    self._launch()
            except Exception:
                # A database outage must not end the manager; the next poll retries.
                logger.exception("Job manager iteration failed")
            self._stop_event.wait(self.settings.job_poll_seconds)

    def stop(self) -> None:
        """Stop workers and put their jobs back in the queue."""
        self._stop_event.set()
        self.join(timeout=15)
        for job_id, item in list(self.running.items()):
            self._kill(item)
            try:
                with session_scope() as session:
                    self._requeue_or_fail(session, get_job(session, job_id, lock=True), item.token)
            except Exception:
                logger.exception("Could not requeue job %s; it will be recovered at the next start", job_id)
        self.running.clear()
        if self._lock is not None:
            # Closing the raw connection releases the session-level lock.
            self._lock.invalidate()
            self._lock.close()
            self._lock = None

    def _hold_lock(self) -> bool:
        if self._lock is not None:
            try:
                self._lock.execute(text("SELECT 1"))
                return True
            except Exception:
                logger.warning("Lost the job manager lock connection")
                self._lock.invalidate()
                self._lock.close()
                self._lock = None
        connection = get_engine().connect().execution_options(isolation_level="AUTOCOMMIT")
        if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_KEY}):
            connection.close()
            return False
        self._lock = connection
        self._recover()
        return True

    def _recover(self) -> None:
        """Handle jobs left running by a server that stopped without cleaning up."""
        with session_scope() as session:
            for job in session.scalars(select(Job).where(Job.status == "running").with_for_update()):
                if job.id not in self.running:
                    logger.warning("Recovering interrupted job %s", job.id)
                    self._requeue_or_fail(session, job, job.run_token)

    def _requeue_or_fail(self, session, job: Job, token: uuid.UUID | None) -> None:
        if job.status != "running" or job.run_token != token:
            return
        if job.cancel_requested:
            finish(session, job, "cancelled", error_code="cancelled", error_message="Cancelled while running.")
        elif job.attempts < self.settings.job_max_attempts:
            # A new token is issued at launch, so an old worker can no longer write to the job.
            job.status, job.run_token, job.pid = "pending", None, None
            job.progress_current = job.progress_total = None
            job.progress_message = "Waiting to restart after an interruption"
        else:
            message = "The job was interrupted repeatedly and will not be retried."
            finish(session, job, "failed", error_code="interrupted", error_message=message)

    def _launch(self) -> None:
        while len(self.running) < self.settings.job_workers:
            with session_scope() as session:
                job = session.scalar(
                    select(Job)
                    .where(Job.status == "pending")
                    .order_by(Job.created_at)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                if job is None:
                    return
                job.status, job.run_token = "running", uuid.uuid4()
                job.started_at = job.heartbeat_at = utcnow()
                job.attempts += 1
                job.progress_message = "Starting"
                job_id, token = job.id, job.run_token
            self._spawn(job_id, token)

    def _spawn(self, job_id: uuid.UUID, token: uuid.UUID) -> None:
        log_path = storage.area_root("logs") / "jobs" / f"{job_id}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(log_path, "ab")
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "app.workers.run_job", str(job_id), str(token)],
                cwd=BACKEND_DIR,
                env={**os.environ, "TP_PARENT_PID": str(os.getpid())},
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                creationflags=flags,
            )
        except OSError as exc:
            log.close()
            self._end(job_id, token, "start_failed", f"The worker process could not start: {exc.strerror}")
            return
        self.running[job_id] = Running(token, process, log, time.monotonic())
        with session_scope() as session:
            job = get_job(session, job_id, lock=True)
            if job.run_token == token:
                job.pid = process.pid
        logger.info("job started", extra={"job_id": str(job_id), "pid": process.pid})

    def _supervise(self) -> None:
        for job_id, item in list(self.running.items()):
            code = item.process.poll()
            if code is not None:
                item.log.close()
                del self.running[job_id]
                # Normally the worker has already stored the outcome, making this a no-op.
                self._end(job_id, item.token, "worker_crashed", f"The worker process ended unexpectedly (code {code}).")
                logger.info("job ended", extra={"job_id": str(job_id), "exit_code": code})
                continue
            now = time.monotonic()
            if now - item.started > self.settings.job_timeout_seconds:
                self._abort(job_id, item, "timeout", f"The job exceeded {self.settings.job_timeout_seconds} seconds.")
            elif _memory_mb(item.process.pid) > self.settings.job_max_memory_mb:
                self._abort(job_id, item, "memory_limit", f"The job exceeded {self.settings.job_max_memory_mb} MB.")
            else:
                self._check_cancel(job_id, item, now)

    def _check_cancel(self, job_id: uuid.UUID, item: Running, now: float) -> None:
        """Workers stop themselves at the next progress update; force it after a grace period."""
        if item.cancel_seen is None:
            with session_scope() as session:
                if session.scalar(select(Job.cancel_requested).where(Job.id == job_id)):
                    item.cancel_seen = now
        elif now - item.cancel_seen > CANCEL_GRACE_SECONDS:
            self._abort(job_id, item, "cancelled", "Cancelled while running.", status="cancelled")

    def _abort(self, job_id: uuid.UUID, item: Running, code: str, message: str, status: str = "failed") -> None:
        self._kill(item)
        self.running.pop(job_id, None)
        self._end(job_id, item.token, code, message, status)

    def _end(self, job_id: uuid.UUID, token: uuid.UUID, code: str, message: str, status: str = "failed") -> None:
        with session_scope() as session:
            job = get_job(session, job_id, lock=True)
            if job.status == "running" and job.run_token == token:
                finish(session, job, status, error_code=code, error_message=message)

    @staticmethod
    def _kill(item: Running) -> None:
        # On Windows a venv python.exe is a launcher, so the real worker is its child.
        try:
            parent = psutil.Process(item.process.pid)
            for process in [*parent.children(recursive=True), parent]:
                try:
                    process.kill()
                except psutil.NoSuchProcess:
                    pass
        except psutil.NoSuchProcess:
            pass
        item.process.wait(timeout=10)
        item.log.close()


def _memory_mb(pid: int) -> float:
    total = 0
    try:
        parent = psutil.Process(pid)
        for process in [parent, *parent.children(recursive=True)]:
            try:
                total += process.memory_info().rss
            except psutil.NoSuchProcess:
                pass
    except psutil.NoSuchProcess:
        pass
    return total / (1024 * 1024)
