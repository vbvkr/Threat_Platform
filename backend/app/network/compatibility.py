"""The feature compatibility matrix between CIC-IDS-Collection and packet captures."""

import json
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict
from app.data import cic
from app.ml import data
from app.ml.features import ACTIVE_TIMEOUT_US, CAPTURE_FEATURES, CONFIRMED, DEFINITIONS, IDLE_THRESHOLD_US, measure_evidence
from app.models import Dataset, DatasetSplit, DatasetVersion

PREDICTION_BASIS = (
    "Made by a reduced-feature model from features whose definitions were confirmed inside CIC-IDS-Collection. "
    "Agreement with the original extractor on the original captures could not be tested, because those captures are "
    "not available here. Treat the prediction as a lead to check."
)
INDIRECT = {"identity": "A count, sum or maximum used as an operand in the identities of other confirmed features"}
LIMITATIONS = [
    "The original CIC packet captures are not available locally, so extracted flows were never compared with dataset rows.",
    "Flow ends follow CICFlowMeter's published behaviour (first FIN, or 120 s after the first packet). The rows cannot confirm it.",
    "The dataset has no flow with a single packet or zero duration. Such flows are stored but not scored.",
    "Only TCP and UDP flows are scored. ICMP and other protocols are stored for inspection.",
    "Part of the dataset counted 6 bytes of Ethernet padding as payload. Training treats those flows as empty, as this extractor does.",
    "Some source rows hold IAT values rounded to three significant digits.",
    "The dataset was recorded in laboratory networks. Detection quality on other networks is unknown.",
]


@lru_cache(maxsize=4)
def _evidence(folder: str, split_id: str) -> dict[str, dict]:
    """Measured once per split from its training rows, then kept in the storage area for derived files."""
    from app.core import storage
    from app.core.storage import write_text_atomic

    cached = storage.area_root("processed") / f"feature-evidence-{split_id}.json"
    if cached.is_file():
        return json.loads(cached.read_text("utf-8"))
    import pyarrow.parquet as pq

    evidence = measure_evidence(pq.read_table(Path(folder) / "train.parquet").to_pandas())
    cached.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(cached, json.dumps(evidence, indent=1))
    return evidence


def primary_split(session: Session) -> uuid.UUID:
    split = session.scalar(
        select(DatasetSplit.id)
        .join(DatasetVersion, DatasetSplit.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .where(Dataset.kind == "primary")
        .order_by(DatasetSplit.created_at.desc())
        .limit(1)
    )
    if split is None:
        raise Conflict("no_split", "Build a split of CIC-IDS-Collection first.")
    return split


def matrix(session: Session) -> dict[str, Any]:
    info = data.load_split_info(session, primary_split(session))
    missing = [d.name for d in DEFINITIONS if d.name not in info.preprocessor.features]
    if missing:
        raise Conflict("different_schema", f"The split lacks features of the matrix: {missing}")
    evidence = _evidence(str(info.folder), info.id)
    return {
        "split_id": info.id,
        "capture_feature_set": CAPTURE_FEATURES,
        "features": [
            {
                "feature": d.name,
                "status": d.status,
                "in_capture_model": d.status == CONFIRMED,
                "unit": cic.feature_unit(d.name),
                "direction": d.direction,
                "definition": d.definition,
                "note": d.note or None,
                "evidence": evidence.get(d.name) or (INDIRECT if d.status == CONFIRMED else None),
            }
            for d in DEFINITIONS
        ],
        "status_meaning": {
            "confirmed": "Computable from packets, and the definition holds as an identity on dataset rows.",
            "probable": "Computable from packets, but the exact rule cannot be confirmed from the rows. Not used.",
            "unreliable": "Corrupt or unexplained values in the dataset. Not used.",
        },
        "timing": {
            "clock": "capture timestamps in microseconds",
            "active_timeout_seconds": ACTIVE_TIMEOUT_US / 1e6,
            "idle_threshold_seconds": IDLE_THRESHOLD_US / 1e6,
            "termination": "first FIN (TCP), 120 s after the first packet, or the end of the capture",
        },
        "limitations": LIMITATIONS,
    }
