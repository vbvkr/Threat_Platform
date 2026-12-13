"""Administration commands. Run inside backend: python -m app.cli <command>"""

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

from sqlalchemy import select

from app.core.config import PROJECT_ROOT, get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.core.storage import ensure_areas
from app.data import cic
from app.data.preprocessing import PreprocessingConfig
from app.database.session import session_scope
from app.models import Dataset
from app.services import datasets, jobs
from app.services.schema_registry import register_config, register_schema
from app.services.sqlite_import import import_sqlite
from app.workers.manager import JobManager

CONFIG_NAME = "cic-baseline"
PROVENANCE = {
    "collection": cic.PRIMARY_NAME,
    "associated_sources": ["CIC-IDS2017", "CSE-CIC-IDS2018", "CIC DoS 2017", "CSE-CIC-DDoS2019"],
    "per_row_source_available": False,
    "licence": "Not recorded in the local file. Confirm it at the original download page before redistribution.",
}


def wait_for(job_id: uuid.UUID) -> dict:
    """Follow a job. If no server is running, this process supplies the worker."""
    manager = JobManager()
    manager.start()
    shown = None
    try:
        while True:
            with session_scope() as session:
                job = jobs.get_job(session, job_id)
                status, message, percent = job.status, job.progress_message, job.progress_percent
                outcome = {"job_id": str(job_id), "status": status, "result": job.result, "error": job.error_message}
            line = f"  {message}" + (f" ({percent:.0f}%)" if percent is not None else "")
            if status == "running" and line != shown:
                print(line, flush=True)
                shown = line
            if status not in jobs.ACTIVE:
                return outcome
            time.sleep(1)
    finally:
        manager.stop()


def register_primary(_: argparse.Namespace) -> dict:
    with session_scope() as session:
        dataset, version, created = datasets.register_local(
            session, cic.PRIMARY_FILE, cic.PRIMARY_NAME, "primary", PROVENANCE
        )
        if version.status == "ready":
            return {"dataset_id": str(dataset.id), "created": False, "status": "ready"}
        dataset_id, job_id = dataset.id, jobs.enqueue_profile(session, dataset, version).id
    return {"dataset_id": str(dataset_id), "created": created, **wait_for(job_id)}


def split_primary(args: argparse.Namespace) -> dict:
    with session_scope() as session:
        dataset = session.scalar(select(Dataset).where(Dataset.kind == "primary"))
        if dataset is None or dataset.current.status != "ready":
            raise AppError("not_ready", "Run register-primary first.")
        version = dataset.current
        names = cic.feature_names(datasets.version_source(version))
        config = PreprocessingConfig(
            label_column=cic.DETAILED_LABEL,
            class_column=cic.BROAD_LABEL,
            benign_label=cic.BENIGN,
            valid_ranges={n: cic.valid_range(n) for n in names},
            target_rows=args.rows,
            seed=args.seed,
        )
        record, _ = register_config(session, CONFIG_NAME, config)
        payload = {"dataset_version_id": str(version.id), "preprocessing_config_id": str(record.id)}
        job_id = jobs.enqueue(session, "dataset_split", payload, dataset.id).id
        config_version = record.version
    return {"config": f"{CONFIG_NAME} v{config_version}", **wait_for(job_id)}


def register_legacy_schema(_: argparse.Namespace) -> dict:
    """Record the input contract of the original synthetic-data model."""
    metadata = json.loads((PROJECT_ROOT / "backend/artifacts/best_model_metadata.json").read_text("utf-8"))
    with session_scope() as session:
        schema, created = register_schema(
            session,
            "legacy-synthetic-flow",
            [{"name": n, "data_type": "float"} for n in metadata["features"]],
            description="Input of the original model, trained on synthetic data only",
            requirements={"missing_values": "median (inside the saved pipeline)", "infinite_values": "missing"},
        )
        return {"schema": f"{schema.name} v{schema.version}", "features": len(schema.columns), "created": created}


def run_import(args: argparse.Namespace) -> dict:
    with session_scope() as session:
        return import_sqlite(session, Path(args.source))


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="ThreatPlatform administration")
    commands = parser.add_subparsers(required=True)
    commands.add_parser("register-primary", help="register and profile CIC-IDS-Collection").set_defaults(
        run=register_primary
    )
    split = commands.add_parser("split-primary", help="build a reproducible train/validation/test split")
    split.add_argument("--rows", type=int, default=600_000, help="total rows to select (default 600000)")
    split.add_argument("--seed", type=int, default=20261214)
    split.set_defaults(run=split_primary)
    commands.add_parser("register-legacy-schema", help="record the original model's input schema").set_defaults(
        run=register_legacy_schema
    )
    sqlite = commands.add_parser("import-sqlite", help="import the original SQLite investigations")
    sqlite.add_argument("source", help="path of the SQLite file; it is opened read-only")
    sqlite.set_defaults(run=run_import)

    args = parser.parse_args()
    settings = get_settings()
    configure_logging("WARNING", settings.log_format)
    ensure_areas()
    try:
        result = args.run(args)
    except AppError as exc:
        print(f"Error [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, default=str))
    return 1 if result.get("status") in ("failed", "cancelled") else 0


if __name__ == "__main__":
    sys.exit(main())
