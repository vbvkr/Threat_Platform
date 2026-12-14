"""Model registry: storing, registering, activating and rolling back model versions."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict, NotFound
from app.database.base import utcnow
from app.ml import artifacts
from app.models import ModelDeployment, ModelEvaluation, ModelVersion
from app.models.ml import SLOTS


def get_model(session: Session, model_id: uuid.UUID) -> ModelVersion:
    model = session.get(ModelVersion, model_id)
    if model is None:
        raise NotFound("Model", model_id)
    return model


def store(session: Session, bundle, values: dict[str, Any], validation: dict[str, Any]) -> ModelVersion:
    """Save the artifact and add the next version of its name. Nothing existing is changed."""
    model_id = uuid.uuid4()
    try:
        file = artifacts.save(bundle, model_id)
        session.add(file)
        session.flush()
        # Serialises version numbers of one name between concurrent transactions.
        session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"model:{values['name']}"))))
        latest = session.scalar(select(func.max(ModelVersion.version)).where(ModelVersion.name == values["name"])) or 0
        model = ModelVersion(id=model_id, version=latest + 1, artifact_file_id=file.id, **values)
        model.details = {**model.details, "libraries": artifacts.library_versions()}
        session.add(model)
        session.flush()
        session.add(ModelEvaluation(model_version_id=model_id, subset="validation", independence="held_out", metrics=validation))
        session.flush()
    except BaseException:
        artifacts.discard(model_id)
        raise
    return model


def register(session: Session, model_id: uuid.UUID) -> ModelVersion:
    """Accept a trained candidate. Its artifact is loaded once to prove that it is usable."""
    model = get_model(session, model_id)
    bundle = artifacts.bundles.get(model)
    if bundle.features != model.preprocessing["features"]:
        raise Conflict("inconsistent_model", "The artifact does not match its registry entry.")
    model.registered_at = model.registered_at or utcnow()
    session.commit()
    return model


def slot_of(model: ModelVersion) -> str:
    purpose = "flow" if model.feature_set == "full" else "capture"
    return f"{purpose}-{'anomaly' if model.kind == 'anomaly' else 'classifier'}"


def active_deployment(session: Session, slot: str) -> ModelDeployment | None:
    if slot not in SLOTS:
        raise AppError("unknown_slot", f"Unknown slot. Choose one of {list(SLOTS)}.", 422)
    return session.scalar(
        select(ModelDeployment).where(ModelDeployment.slot == slot, ModelDeployment.deactivated_at.is_(None))
    )


def active_model(session: Session, slot: str) -> ModelVersion | None:
    deployment = active_deployment(session, slot)
    return deployment.model if deployment else None


def _switch(session: Session, slot: str, model: ModelVersion, action: str, previous_id: int | None) -> ModelDeployment:
    artifacts.bundles.get(model)  # Fails before the switch when the artifact is missing or changed.
    current = active_deployment(session, slot)
    if current:
        current.deactivated_at = utcnow()
        session.flush()
    deployment = ModelDeployment(slot=slot, model_version_id=model.id, action=action, previous_id=previous_id)
    session.add(deployment)
    session.commit()
    session.refresh(model)
    return deployment


def _lock_slot(session: Session, slot: str) -> None:
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"slot:{slot}"))))


def activate(session: Session, model_id: uuid.UUID) -> ModelDeployment:
    """Use a registered model for new predictions in the slot that matches its kind and features."""
    model = get_model(session, model_id)
    if model.registered_at is None:
        raise Conflict("not_registered", "Register the model before activating it.")
    if not any(e.subset == "validation" for e in model.evaluations):
        raise Conflict("not_validated", "The model has no validation results.")
    slot = slot_of(model)
    _lock_slot(session, slot)
    current = active_deployment(session, slot)
    if current and current.model_version_id == model.id:
        raise Conflict("already_active", "This model is already active.")
    return _switch(session, slot, model, "activate", current.id if current else None)


def rollback(session: Session, slot: str) -> ModelDeployment:
    """Return to the model that was active before the current one."""
    _lock_slot(session, slot)
    current = active_deployment(session, slot)
    previous = session.get(ModelDeployment, current.previous_id) if current and current.previous_id else None
    if previous is None:
        raise Conflict("nothing_to_roll_back", "There is no earlier model in this slot.")
    return _switch(session, slot, previous.model, "rollback", previous.previous_id)


def resolve(session: Session, model_id: uuid.UUID | None, slot: str) -> ModelVersion:
    """The requested registered model, or the active one of a slot."""
    if model_id is None:
        model = active_model(session, slot)
        if model is None:
            raise Conflict("no_active_model", f"No model is active for '{slot}'. Activate one or choose a model.")
        return model
    model = get_model(session, model_id)
    if model.registered_at is None:
        raise Conflict("not_registered", "Only registered models can be used for inference.")
    return model
