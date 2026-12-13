"""One-way, verified import of investigations from the original SQLite database.

The source is opened read-only. Identifiers are preserved. Everything happens in one
transaction that is rolled back unless every stored value matches the source.
"""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflict
from app.models import Flow, Investigation

INVESTIGATION_FIELDS = (
    "id", "filename", "created_at", "total_flows", "malicious_count", "risk_score", "breakdown", "analysis_summary",
)
FLOW_FIELDS = ("id", "investigation_id", "row", "prediction", "confidence", "features", "model_version")
JSON_FIELDS = {"breakdown", "analysis_summary", "features"}
CHUNK = 2_000


def _read(connection: sqlite3.Connection, table: str, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    present = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    if not present:
        raise AppError("not_a_threat_database", f"The SQLite file has no '{table}' table.")
    # Older databases lack columns that were added later; those stay null.
    selected = [f for f in fields if f in present]
    quoted = ", ".join(f'"{f}"' for f in selected)
    records = []
    for values in connection.execute(f"SELECT {quoted} FROM {table} ORDER BY id"):
        record = {**dict.fromkeys(fields), **dict(zip(selected, values))}
        for field in JSON_FIELDS & set(fields):
            if isinstance(record[field], str):
                record[field] = json.loads(record[field])
        if "created_at" in fields:
            # The old application stored naive UTC timestamps.
            record["created_at"] = datetime.fromisoformat(record["created_at"]).replace(tzinfo=timezone.utc)
        records.append(record)
    return records


def _digest(records: list[dict[str, Any]], fields: tuple[str, ...]) -> str:
    digest = hashlib.sha256()
    for record in records:
        values = [record[f].isoformat() if isinstance(record[f], datetime) else record[f] for f in fields]
        digest.update(json.dumps(values, sort_keys=True).encode())
    return digest.hexdigest()


def _stored(session: Session, model, fields: tuple[str, ...], ids: list[int]) -> list[dict[str, Any]]:
    """Rows as PostgreSQL holds them, restricted to the imported identifiers."""
    columns = [getattr(model, f) for f in fields]
    stmt = select(*columns).where(model.id.between(min(ids), max(ids))).order_by(model.id) if ids else None
    wanted = set(ids)
    rows = [dict(zip(fields, row)) for row in session.execute(stmt)] if ids else []
    for row in rows:
        if "created_at" in row:
            row["created_at"] = row["created_at"].astimezone(timezone.utc)
    return [r for r in rows if r["id"] in wanted]


def import_sqlite(session: Session, path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise AppError("file_missing", f"SQLite file not found: {path}")
    source = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        investigations = _read(source, "investigations", INVESTIGATION_FIELDS)
        flows = _read(source, "flows", FLOW_FIELDS)
    finally:
        source.close()

    known = {r["id"] for r in investigations}
    orphans = [f["id"] for f in flows if f["investigation_id"] not in known]
    if orphans:
        raise AppError("orphaned_flows", f"{len(orphans)} flows reference missing investigations.")
    expected = (_digest(investigations, INVESTIGATION_FIELDS), _digest(flows, FLOW_FIELDS))
    inv_ids, flow_ids = [r["id"] for r in investigations], [f["id"] for f in flows]

    def stored_digests() -> tuple[str, str]:
        return (
            _digest(_stored(session, Investigation, INVESTIGATION_FIELDS, inv_ids), INVESTIGATION_FIELDS),
            _digest(_stored(session, Flow, FLOW_FIELDS, flow_ids), FLOW_FIELDS),
        )

    report = {"source": path.name, "investigations": len(investigations), "flows": len(flows)}
    if session.scalar(select(func.count()).select_from(Investigation).where(Investigation.id.in_(inv_ids))):
        if stored_digests() == expected:
            return {**report, "imported": False, "verified": True, "message": "Already imported; nothing changed."}
        raise Conflict("ids_in_use", "PostgreSQL already holds different investigations with these identifiers.")

    if investigations:
        session.execute(insert(Investigation), investigations)
    for start in range(0, len(flows), CHUNK):
        session.execute(insert(Flow), flows[start : start + CHUNK])
    if stored_digests() != expected:
        session.rollback()
        raise AppError("verification_failed", "Imported data does not match the source. Nothing was saved.", 500)
    for table in ("investigations", "flows"):
        # Explicit identifiers bypass the sequence, so move it past them.
        session.execute(
            text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT COALESCE(MAX(id), 1) FROM {table}))")
        )
    session.commit()
    return {**report, "imported": True, "verified": True}
