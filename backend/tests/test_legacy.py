"""The original API must keep working on PostgreSQL, and SQLite data must survive the move."""

import json
import sqlite3

import pandas as pd
import pytest

from app.core.config import PROJECT_ROOT
from app.core.errors import Conflict
from app.database.session import session_scope
from app.models import Flow, Investigation
from app.services.sqlite_import import import_sqlite

SYNTHETIC = PROJECT_ROOT / "datasets" / "threatscope_dataset.csv"


def test_original_investigation_workflow(client):
    records = pd.read_csv(SYNTHETIC, nrows=40).drop(columns="Label")
    files = {"file": ("legacy.csv", records.to_csv(index=False), "text/csv")}
    created = client.post("/api/investigations", files=files)
    assert created.status_code == 201, created.text
    inv_id = created.json()["id"]
    assert created.json()["stored_flow_records"] == 40

    assert [i["id"] for i in client.get("/api/investigations").json()] == [inv_id]
    page = client.get(f"/api/investigations/{inv_id}", params={"limit": 15}).json()
    assert (page["filtered_count"], len(page["flows"])) == (40, 15)
    assert page["flows"][0]["features"]["Flow Duration"] == pytest.approx(records.iloc[0]["Flow Duration"])

    single = client.post("/api/prediction", json={"features": records.iloc[0].to_dict()}).json()
    assert single["prediction"] == page["flows"][0]["prediction"]
    assert client.get(f"/api/reports/{inv_id}/pdf").content.startswith(b"%PDF")
    assert client.delete(f"/api/investigations/{inv_id}").status_code == 200
    missing = client.get(f"/api/investigations/{inv_id}")
    assert (missing.status_code, missing.json()) == (404, {"detail": "Investigation not found."})
    with session_scope() as session:
        assert session.query(Flow).count() == 0


def make_sqlite(path, risk=50.0):
    """TEST FIXTURE using the oldest schema, which lacks analysis_summary."""
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE investigations (id INTEGER PRIMARY KEY, filename TEXT, created_at DATETIME,"
            " total_flows INTEGER, malicious_count INTEGER, risk_score FLOAT, breakdown JSON)"
        )
        db.execute(
            'CREATE TABLE flows (id INTEGER PRIMARY KEY, investigation_id INTEGER, "row" INTEGER,'
            " prediction TEXT, confidence FLOAT, features JSON, model_version TEXT)"
        )
        breakdown = json.dumps({"DoS": 1, "BENIGN": 1})
        db.execute(
            "INSERT INTO investigations VALUES (70, 'old.csv', '2026-09-30 04:18:06.014555', 2, 1, ?, ?)", (risk, breakdown)
        )
        db.execute("INSERT INTO flows VALUES (900, 70, 0, 'DoS', 0.91, NULL, NULL)")
        db.execute("INSERT INTO flows VALUES (901, 70, 1, 'BENIGN', 0.8, ?, 'v1')", (json.dumps({"a": 1.5}),))
    db.close()


def test_sqlite_import_is_verified_repeatable_and_safe(environment, tmp_path):
    source = tmp_path / "old.db"
    make_sqlite(source)
    before = source.read_bytes()
    with session_scope() as session:
        assert import_sqlite(session, source)["imported"] is True
    with session_scope() as session:
        assert import_sqlite(session, source) == {
            "source": "old.db", "investigations": 1, "flows": 2, "imported": False, "verified": True,
            "message": "Already imported; nothing changed.",
        }
        stored = session.get(Investigation, 70)
        assert stored.created_at.isoformat() == "2026-09-30T04:18:06.014555+00:00"
        assert stored.analysis_summary is None and len(stored.flows) == 2
    assert source.read_bytes() == before

    with session_scope() as session:
        new = Investigation(filename="new.csv")
        session.add(new)
        session.flush()
        assert new.id == 71  # The sequence continues after imported identifiers.

    changed = tmp_path / "changed.db"
    make_sqlite(changed, risk=10.0)
    with pytest.raises(Conflict), session_scope() as session:
        import_sqlite(session, changed)
