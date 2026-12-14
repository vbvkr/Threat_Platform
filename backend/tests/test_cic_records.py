"""Real records from the local CIC-IDS-Collection file. Skipped when the file is absent."""

import io

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pytest
from conftest import parquet_bytes, upload_and_wait

from app.core.config import PROJECT_ROOT
from app.data import cic
from app.data.reader import open_source

PATH = PROJECT_ROOT / "datasets" / cic.PRIMARY_FILE
pytestmark = [pytest.mark.dataset, pytest.mark.skipif(not PATH.is_file(), reason="CIC-IDS-Collection is not present")]


@pytest.fixture(scope="module")
def real_rows() -> pa.Table:
    """Up to 100 consecutive real rows of each label seen in the first 600,000 rows."""
    kept = []
    for index, batch in enumerate(open_source(PATH, "parquet").batches()):
        for label in pc.unique(batch.column(cic.DETAILED_LABEL)).to_pylist():
            kept.append(pa.table(batch.filter(pc.equal(batch.column(cic.DETAILED_LABEL), label)).slice(0, 100)))
        if index >= 9:
            break
    return pa.concat_tables(kept)


def test_local_file_has_the_documented_structure():
    source = open_source(PATH, "parquet")
    assert len(cic.feature_names(source)) == 57
    assert source.names[-2:] == ["Label", "ClassLabel"]


def test_real_records_survive_csv_and_parquet_uploads(client, real_rows):
    buffer = io.BytesIO()
    pacsv.write_csv(real_rows, buffer)
    expected = pd.Series(real_rows["Label"].to_pylist()).value_counts().to_dict()
    profiles = []
    for content, filename in ((parquet_bytes(real_rows), "cic.parquet"), (buffer.getvalue(), "cic.csv")):
        dataset, job = upload_and_wait(client, content, filename)
        assert job["status"] == "completed", job
        profile = client.get(f"/api/v1/datasets/{dataset['id']}/profile").json()["profile"]
        assert {d["value"]: d["count"] for d in profile["labels"]["Label"]["distribution"]} == expected
        profiles.append(profile)
    for a, b in zip(profiles[0]["columns"], profiles[1]["columns"]):
        assert a["name"] == b["name"]
        if a["type"] in ("integer", "float"):
            assert a["max"] == pytest.approx(b["max"], rel=1e-6), a["name"]


def test_real_records_match_a_cic_schema_and_not_the_legacy_one(client, real_rows):
    names = [n for n in real_rows.schema.names if n not in ("Label", "ClassLabel")]
    cic_schema = client.post(
        "/api/v1/feature-schemas",
        json={"name": "cic", "columns": [{"name": n, "data_type": "float"} for n in names]},
    ).json()
    other = client.post(
        "/api/v1/feature-schemas",
        json={"name": "other", "columns": [{"name": "Source Port", "data_type": "float"}]},
    ).json()
    dataset, _ = upload_and_wait(client, parquet_bytes(real_rows.slice(0, 200)), "compat.parquet")
    url = f"/api/v1/datasets/{dataset['id']}/compatibility"
    assert client.post(url, json={"feature_schema_id": cic_schema["id"]}).json()["compatible"] is True
    assert client.post(url, json={"feature_schema_id": other["id"]}).json()["compatible"] is False
