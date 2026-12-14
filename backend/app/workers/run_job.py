"""Entry point of one job subprocess: python -m app.workers.run_job <job_id> <run_token>."""

import logging
import os
import sys
import threading
import time
import uuid

import psutil
from sqlalchemy import update

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.database.base import utcnow
from app.database.session import session_scope
from app.models import Job
from app.services.jobs import finish, get_job
from app.workers.handlers import HANDLERS

logger = logging.getLogger("app.worker")
PROGRESS_INTERVAL = 0.5
HEARTBEAT_INTERVAL = 2.0


class JobCancelled(Exception):
    pass


class JobContext:
    def __init__(self, job_id: uuid.UUID, token: uuid.UUID):
        self.job_id, self.token = job_id, token
        self._last, self._stage = 0.0, None

    def progress(self, current: int | None, total: int | None, message: str) -> None:
        """Store measured progress, at most twice a second, and honour cancellation."""
        now = time.monotonic()
        if message == self._stage and now - self._last < PROGRESS_INTERVAL:
            return
        self._last, self._stage = now, message
        with session_scope() as session:
            cancelled = session.execute(
                update(Job)
                .where(Job.id == self.job_id, Job.run_token == self.token)
                .values(progress_current=current, progress_total=total, progress_message=message)
                .returning(Job.cancel_requested)
            ).scalar_one_or_none()
        if cancelled is None or cancelled:
            raise JobCancelled


def _handler(job_type: str):
    if job_type in HANDLERS:
        return HANDLERS[job_type]
    # Imported on demand: dataset jobs do not need the machine learning libraries.
    from app.workers.ml_handlers import ML_HANDLERS

    return ML_HANDLERS[job_type]


def _heartbeat(ctx: JobContext) -> None:
    """Show liveness, and stop this process if the server that started it has gone."""
    parent = os.environ.get("TP_PARENT_PID")
    while True:
        time.sleep(HEARTBEAT_INTERVAL)
        if parent and not psutil.pid_exists(int(parent)):
            logger.error("Parent process ended; stopping job %s", ctx.job_id)
            os._exit(3)
        try:
            with session_scope() as session:
                session.execute(
                    update(Job).where(Job.id == ctx.job_id, Job.run_token == ctx.token).values(heartbeat_at=utcnow())
                )
        except Exception:
            logger.exception("Heartbeat failed")


def run(job_id: uuid.UUID, token: uuid.UUID) -> int:
    with session_scope() as session:
        job = get_job(session, job_id)
        if job.run_token != token or job.status != "running":
            logger.error("Job %s is not assigned to this worker", job_id)
            return 2
        job_type, payload = job.type, job.payload

    ctx = JobContext(job_id, token)
    threading.Thread(target=_heartbeat, args=(ctx,), daemon=True).start()
    outcome: dict = {"status": "completed"}
    try:
        outcome["result"] = _handler(job_type)(ctx, payload)
    except JobCancelled:
        outcome = {"status": "cancelled", "error_code": "cancelled", "error_message": "Cancelled while running."}
    except AppError as exc:
        outcome = {"status": "failed", "error_code": exc.code, "error_message": exc.message}
    except MemoryError:
        outcome = {"status": "failed", "error_code": "out_of_memory", "error_message": "The job ran out of memory."}
    except Exception as exc:
        logger.exception("Job %s failed", job_id)
        message = f"Unexpected {type(exc).__name__}. Details are in the job log."
        outcome = {"status": "failed", "error_code": "internal_error", "error_message": message}

    with session_scope() as session:
        job = get_job(session, job_id, lock=True)
        if job.run_token != token:
            return 2
        finish(session, job, **outcome)
    return 0 if outcome["status"] == "completed" else 1


if __name__ == "__main__":
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    sys.exit(run(uuid.UUID(sys.argv[1]), uuid.UUID(sys.argv[2])))
