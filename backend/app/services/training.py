"""Queueing training work. The work itself runs in job subprocesses (app.workers.ml_handlers)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.ml.anomaly import AnomalyConfig
from app.ml.data import load_split_info
from app.ml.training import EnsembleConfig, TrainingConfig
from app.models import Job, ModelVersion, TrainingRun
from app.services import jobs
from app.services.registry import get_model

TRAINING_JOBS = ("model_train", "ensemble_train", "anomaly_train")


def _enqueue(session: Session, job_type: str, run: TrainingRun) -> TrainingRun:
    queued = session.scalar(select(func.count()).select_from(Job).where(Job.type.in_(TRAINING_JOBS), Job.status.in_(jobs.ACTIVE)))
    if queued >= get_settings().max_queued_training_jobs:
        raise AppError("too_many_training_jobs", "Too many training jobs are waiting. Cancel some or try later.", 429)
    session.add(run)
    session.flush()
    run.job_id = jobs.enqueue(session, job_type, {"training_run_id": str(run.id)}).id
    session.commit()
    session.refresh(run)
    return run


def start(session: Session, config: TrainingConfig) -> TrainingRun:
    load_split_info(session, config.split_id)  # Rejects unknown splits and other datasets now, not in the job.
    return _enqueue(session, "model_train", TrainingRun(
        name=config.name, algorithm=config.algorithm, target=config.target, feature_set=config.feature_set,
        split_id=config.split_id, config=config.model_dump(mode="json"),
    ))


def start_anomaly(session: Session, config: AnomalyConfig) -> TrainingRun:
    load_split_info(session, config.split_id)
    return _enqueue(session, "anomaly_train", TrainingRun(
        name=config.name, algorithm=config.algorithm, target="anomaly", feature_set=config.feature_set,
        split_id=config.split_id, config=config.model_dump(mode="json"),
    ))


def ensemble_members(session: Session, config: EnsembleConfig) -> list[ModelVersion]:
    if len(set(config.member_ids)) != len(config.member_ids):
        raise AppError("repeated_member", "Each member can be used once.", 422)
    members = [get_model(session, i) for i in config.member_ids]
    if any(m.kind != "classifier" for m in members):
        raise AppError("invalid_member", "Only individual classifiers can be ensemble members.", 422)
    if len({(m.split_id, m.target, m.feature_set) for m in members}) != 1:
        raise AppError("incompatible_members", "Members must share the split, the target and the feature set.", 422)
    return members


def start_ensemble(session: Session, config: EnsembleConfig) -> TrainingRun:
    first = ensemble_members(session, config)[0]
    return _enqueue(session, "ensemble_train", TrainingRun(
        name=config.name, algorithm=config.method, target=first.target, feature_set=first.feature_set,
        split_id=first.split_id, config=config.model_dump(mode="json"),
    ))


def start_test_evaluation(session: Session, model_id: uuid.UUID) -> Job:
    """The test part may be scored once per registered model, so it cannot guide tuning."""
    model = get_model(session, model_id)
    if model.registered_at is None:
        raise Conflict("not_registered", "Register the model before its final test evaluation.")
    if any(e.subset == "test" for e in model.evaluations):
        raise Conflict("already_evaluated", "This model already has its final test result.")
    for job in session.scalars(select(Job).where(Job.type == "model_test", Job.status.in_(jobs.ACTIVE))):
        if job.payload.get("model_version_id") == str(model_id):
            raise Conflict("already_running", "The test evaluation is already queued.", {"job_id": job.id})
    job = jobs.enqueue(session, "model_test", {"model_version_id": str(model_id)})
    session.commit()
    return job


def get_run(session: Session, run_id: uuid.UUID) -> TrainingRun:
    run = session.get(TrainingRun, run_id)
    if run is None:
        raise NotFound("Training run", run_id)
    return run
