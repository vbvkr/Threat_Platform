# Testing

For developers. The latest results are in [MIDTERM_TEST_RESULTS.md](MIDTERM_TEST_RESULTS.md).

## Backend

PostgreSQL must run. The tests create and remove their own databases and folders.

```powershell
.\scripts\db.ps1 start
cd backend
..\.venv\Scripts\python.exe -m pytest                       # everything, about 7 minutes
..\.venv\Scripts\python.exe -m pytest tests\test_soc.py     # one file
..\.venv\Scripts\python.exe -m alembic check                # models and migrations agree
```

| File | Covers |
| --- | --- |
| `test_cic_records.py`, `test_data_engine.py`, `test_schemas_and_splits.py` | Dataset reading, profiles, schemas, splits |
| `test_database.py`, `test_jobs.py` | Migrations, constraints, job processes, cancelling, limits |
| `test_uploads.py`, `test_security.py` | Upload checks, origins, hosts, file names, unsafe input |
| `test_ml_units.py`, `test_ml_api.py` | Metrics, training, registry, inference, explanations, anomaly detection |
| `test_flows.py`, `test_monitoring.py` | Flow features against hand-calculated values, captures, replay, live sessions with generated packets |
| `test_detection_units.py`, `test_soc.py` | Conditions, rules, checks, alerts, cases, hunting, validation, retention, reports |
| `test_legacy.py` | The older ThreatScope API |

## Web interface

```powershell
cd frontend
npm run typecheck
npm run lint
npm run build
npm run e2e            # browser tests, about 6 minutes
```

`npm run e2e` needs a build, Microsoft Edge, the files of `python -m app.demo`, and PostgreSQL. **Stop the platform first**, because the database is copied as a
template. The copy `threatplatform_sandbox` keeps the dataset and models and is emptied of everything else. The API runs on port 8100 and the interface on 3100. The real
database is never changed.

| Project | Covers |
| --- | --- |
| `workflows` | Workflows A to M: files, training, explanation, capture, monitoring notice, replay, rules, validation, hunting, cases, re-analysis, reports |
| `pages` | Every page at 1920, 1366 and 420 pixels without overflow or console errors; WCAG A and AA rules (axe); keyboard; error states |
| `after-restart` | Workflow N: all records are still there after both servers restart |

`node tests/run.mjs --keep` reuses the copy. `--serve` starts the servers on the copy and waits, for example for trying things out.

## After an API change

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.api_reference     # docs/API_REFERENCE.md
cd ..\frontend
npm run api                                          # generates the TypeScript types; a wrong use then fails the type check
```

## Not covered by automated tests

Real live capture, a first installation on a fresh computer, browsers other than Edge, and long or heavy load.
