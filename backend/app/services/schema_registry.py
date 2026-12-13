"""Versioned feature schemas, preprocessing configurations and compatibility checks."""

import difflib
import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict
from app.data.preprocessing import PreprocessingConfig
from app.models import FeatureSchema, FeatureSchemaColumn, PreprocessingConfigRecord

COLUMN_KEYS = ("name", "data_type", "role", "required", "unit")


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _next_version(session: Session, model, name: str) -> int:
    return (session.scalar(select(func.max(model.version)).where(model.name == name)) or 0) + 1


def _insert_or_get(session: Session, model, name: str, digest: str, build):
    """Return the stored record with this content, or add it as the next version."""
    find = select(model).where(model.name == name, model.content_hash == digest)
    if existing := session.scalar(find):
        return existing, False
    record = build(_next_version(session, model, name))
    try:
        with session.begin_nested():
            session.add(record)
    except IntegrityError as exc:
        if existing := session.scalar(find):
            return existing, False
        raise Conflict("version_conflict", f"'{name}' changed at the same time. Try again.") from exc
    return record, True


def register_schema(
    session: Session,
    name: str,
    columns: list[dict[str, Any]],
    description: str | None = None,
    requirements: dict[str, Any] | None = None,
) -> tuple[FeatureSchema, bool]:
    """Store an ordered schema. Identical content returns the existing version."""
    defaults = {"role": "feature", "required": True, "unit": None}
    columns = [{k: {**defaults, **c}[k] for k in COLUMN_KEYS} for c in columns]
    names = [c["name"] for c in columns]
    if len(set(names)) != len(names):
        raise AppError("duplicate_columns", "A schema cannot repeat a column name.", 422)
    if not any(c["role"] == "feature" for c in columns):
        raise AppError("no_features", "A schema needs at least one feature column.", 422)
    requirements = requirements or {}

    def build(version: int) -> FeatureSchema:
        return FeatureSchema(
            name=name,
            version=version,
            description=description,
            content_hash=digest,
            preprocessing_requirements=requirements,
            columns=[FeatureSchemaColumn(position=i, **c) for i, c in enumerate(columns)],
        )

    digest = _hash({"columns": columns, "requirements": requirements})
    return _insert_or_get(session, FeatureSchema, name, digest, build)


def register_config(
    session: Session, name: str, config: PreprocessingConfig
) -> tuple[PreprocessingConfigRecord, bool]:
    digest = config.content_hash()

    def build(version: int) -> PreprocessingConfigRecord:
        return PreprocessingConfigRecord(
            name=name, version=version, content_hash=digest, config=config.model_dump(mode="json")
        )

    return _insert_or_get(session, PreprocessingConfigRecord, name, digest, build)


def check_compatibility(
    schema: FeatureSchema, columns: list[dict[str, Any]], profile: dict[str, Any] | None
) -> dict[str, Any]:
    """Compare measured dataset columns with a schema.

    Names must match exactly. Similar names are offered as hints only, because a guess
    about a column's meaning would silently corrupt predictions.
    """
    actual = {c["name"]: c for c in columns}
    measured = {c["name"]: c for c in (profile or {}).get("columns", [])}
    rows = (profile or {}).get("row_count")
    features = [c for c in schema.columns if c.role == "feature"]
    errors: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []

    missing = [c.name for c in features if c.required and c.name not in actual]
    unexpected = [n for n in actual if n not in {c.name for c in schema.columns}]
    for name in missing:
        hints = difflib.get_close_matches(name, unexpected, n=2, cutoff=0.75)
        errors.append({"code": "missing_column", "column": name, "similar_columns": hints})

    for column in features:
        found = actual.get(column.name)
        if found is None:
            continue
        kind = found["type"]
        stats = measured.get(column.name, {})
        if rows and stats.get("missing") == rows:
            errors.append({"code": "no_values", "column": column.name})
        elif column.data_type != kind and {column.data_type, kind} != {"integer", "float"}:
            errors.append({"code": "wrong_type", "column": column.name, "expected": column.data_type, "found": kind})
        elif column.data_type == "integer" and kind == "float":
            notes.append({"code": "float_for_integer", "column": column.name})
        for code in ("missing", "infinite"):
            if stats.get(code) and stats["missing"] != rows:
                notes.append({"code": f"{code}_values", "column": column.name, "count": stats[code]})
        low, high = (schema.preprocessing_requirements.get("valid_ranges") or {}).get(column.name, (None, None))
        if stats.get("min") is not None and (
            (low is not None and stats["min"] < low) or (high is not None and stats["max"] > high)
        ):
            notes.append({"code": "values_outside_valid_range", "column": column.name, "valid_range": [low, high]})

    expected_order = [c.name for c in features if c.name in actual]
    actual_order = [n for n in actual if n in set(expected_order)]
    compatible = not errors
    return {
        "compatible": compatible,
        "schema": {"id": str(schema.id), "name": schema.name, "version": schema.version},
        "matched_features": len(expected_order),
        "required_features": sum(c.required for c in features),
        "missing_columns": missing,
        "unexpected_columns": unexpected,
        "ordering_matches": expected_order == actual_order,
        "errors": errors,
        "notes": notes,
        "units": {
            "expected": {c.name: c.unit for c in features if c.unit},
            "verified": False,
            "message": "Units cannot be verified from values. Confirm that the source uses the expected units.",
        },
        "preprocessing_required": schema.preprocessing_requirements if compatible else None,
    }
