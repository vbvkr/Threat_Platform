"""A separate copy of the platform for browser tests and rehearsals. Run inside backend.

  python -m app.sandbox serve [--port 8100] [--origin http://localhost:3100] [--keep]

Copies the database to `threatplatform_sandbox`, keeps the training dataset, models and evaluations, removes everything else
from the copy, links the model and split files into storage/sandbox and starts the API on them. Nothing that happens there reaches the real data. Without --keep, an earlier sandbox is replaced.
The real API must be stopped while the copy is made, because PostgreSQL copies only idle databases.
"""

import argparse
import os
import shutil
import sys

from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import OperationalError

from app.core.config import PROJECT_ROOT, get_settings
from app.database.temporary import _remove_read_only

NAME = "threatplatform_sandbox"
FOLDER = PROJECT_ROOT / "storage" / "sandbox"
LINKED = ("models", "splits", "processed")
EMPTIED = ("reports", "cases", "historical_analyses", "validation_runs", "alerts", "alert_groups", "detection_events", "detection_runs",
           "detection_rules", "monitoring_sessions", "captures", "hosts", "inference_runs", "saved_searches", "search_executions",
           "retention_runs", "activity_events")


def create() -> None:
    settings = get_settings()
    source = make_url(settings.database_url)
    admin = create_engine(source.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{NAME}" WITH (FORCE)'))
        connection.execute(text(f'CREATE DATABASE "{NAME}" TEMPLATE "{source.database}"'))
    admin.dispose()
    copy = create_engine(source.set(database=NAME))
    with copy.begin() as connection:  # Uploaded files are not copied, so their records would point to nothing.
        for table in EMPTIED:
            connection.execute(text(f"DELETE FROM {table}"))
        connection.execute(text("DELETE FROM datasets WHERE kind <> 'primary'"))
        connection.execute(text("DELETE FROM stored_files WHERE area IN ('uploads', 'pcap', 'evidence', 'reports', 'archive')"))
    copy.dispose()
    if FOLDER.exists():
        shutil.rmtree(FOLDER, onerror=_remove_read_only)
    for area in LINKED:
        # Hard links take no space. Artifacts are never rewritten, so both copies stay equal.
        shutil.copytree(settings.storage_root / area, FOLDER / area, copy_function=os.link)


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.sandbox", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["serve"])
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--origin", default="http://localhost:3100")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    if not args.keep:
        try:
            create()
        except OperationalError as exc:
            print(f"The sandbox could not be created. Stop the real API first.\n{exc.orig}", file=sys.stderr)
            return 1
    url = make_url(get_settings().database_url).set(database=NAME).render_as_string(hide_password=False)
    os.environ |= {"TP_DATABASE_URL": url, "TP_STORAGE_ROOT": str(FOLDER), "TP_CORS_ORIGINS": args.origin}
    get_settings.cache_clear()
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
