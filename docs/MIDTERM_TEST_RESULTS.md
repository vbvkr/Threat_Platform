# Mid-term test results

For reviewers and developers. All checks ran on the final code on 2026-12-14, on Windows 11 with an Intel i5-13420H and 16 GB memory.
[TESTING.md](TESTING.md) explains how to repeat them.

## Overview

| Check | Result |
| --- | --- |
| Backend tests | **248 passed**, 0 failed, 0 skipped, 7 min 8 s |
| Database structure against the code (`alembic check`) | No difference |
| Type check and lint of the web interface | No errors |
| Production build | Successful |
| Browser tests | **20 passed**, 0 failed |

## Backend tests per file

| File | Tests | File | Tests |
| --- | --- | --- | --- |
| `test_soc.py` | 45 | `test_flows.py` | 18 |
| `test_ml_api.py` | 43 | `test_monitoring.py` | 16 |
| `test_ml_units.py` | 24 | `test_jobs.py` | 11 |
| `test_detection_units.py` | 23 | `test_data_engine.py` | 10 |
| `test_uploads.py` | 22 | `test_schemas_and_splits.py` | 8 |
| `test_security.py` | 19 | `test_database.py` | 4 |
| `test_legacy.py` | 2 | `test_cic_records.py` | 3 |

## Workflows in a real browser

Microsoft Edge used the built interface, the real API and PostgreSQL on a copy of the platform. Nothing was simulated.

| | Workflow | Result |
| --- | --- | --- |
| A | CSV and Parquet: upload, refuse a wrong schema, refuse a duplicate, score, export | Passed |
| B | Train LightGBM on 20,000 rows, read the log, register the model | Passed |
| C | Explain one prediction with SHAP and LIME | Passed |
| D | Upload a capture, read flows and detections, open an investigation | Passed |
| E | Live monitoring states its availability | Passed. **A live capture itself was not possible** (no Npcap) |
| F | Replay a capture: all 956 flows, no new alert | Passed |
| G | Build a flow rule, test it without alerts, enable it | Passed |
| H | Build a window rule and test it | Passed |
| I | Validate against labelled rows, PDF report | Passed |
| J | Hunt, save the search, export, follow connections | Passed |
| K | Alert, investigation, evidence with checksum, incident, resolution | Passed |
| L | Re-analysis with another model: 956 records compared | Passed |
| M | PDF and CSV reports | Passed |
| N | All records are still there after a restart of both servers | Passed |

## Checks of all pages

30 list pages and 19 detail pages with real records.

| Check | Result |
| --- | --- |
| 1920, 1366 and 420 pixels wide: no sideways scrolling of the page, no error in the console | Passed |
| WCAG A and AA rules that can be checked automatically (axe) | Passed |
| Navigation, search and tables by keyboard | Passed |
| Backend away, unknown record, unknown page: clear message | Passed |

Automatic accessibility checks find only part of all problems. No test with a screen reader was made.

## Scripts

| Script | Tested |
| --- | --- |
| `setup.ps1` | On the prepared development computer (14 s). Not on a fresh computer |
| `migrate.ps1` | On an empty database and on the current one |
| `start.ps1`, `stop.ps1` | Twice in a row each. Servers listened only on 127.0.0.1; nothing was left running afterwards |

## Speed

Median on the real database with the demonstration data, production build.

| API request | ms | API request | ms |
| --- | --- | --- | --- |
| Command Centre overview | 37 | Topology | 72 |
| Trends | 17 | Timeline | 9 |
| Flows | 8 | Datasets | 5 |
| Alerts | 8 | Models | 27 |
| Hosts | 6 | | |

| Pages | Range |
| --- | --- |
| First content | 72 to 268 ms |
| All data shown | 328 to 823 ms |
| Transferred | 583 to 975 KB |
| Script memory in the browser | 8 to 21 MB |

The database was small (956 flows, 454 alerts). Values for a large one were not measured.

## Resources

| Program, idle | Memory |
| --- | --- |
| API with loaded models | 1,132 MB |
| Web server | 144 MB |
| PostgreSQL | 120 MB |

The small training run of workflow B took 18 s in total, 7.6 s of it for fitting, with at most 725 MB. It reached a macro-F1 of 0.8425 on validation rows.
Resource use of the full models is in [PHASE_2_RESULTS.md](PHASE_2_RESULTS.md).

## Model quality

[ML_METHODOLOGY.md](ML_METHODOLOGY.md) has the test results. Results on the demonstration files are in [MIDTERM_DEMO_GUIDE.md](MIDTERM_DEMO_GUIDE.md); they
show the workflow and are not a measure of quality.

## Errors found and corrected in this phase

| Error | Correction |
| --- | --- |
| Threat Hunting results stopped the page | Number format corrected |
| No file could be attached as evidence | File type check corrected |
| "All predictions as CSV" delivered Parquet | CSV added to the API |
| Window alerts showed internal field names | Titles rewritten |
| The investigation page was too wide at 420 pixels | Layout corrected |
| Links in text had too little contrast; scroll areas could not be reached by keyboard | Corrected after the axe check |
| A browser test clicked a list row before the list was loaded | The tests now wait for loaded rows. The application was correct |

## Not tested

Live capture on a real network card, a fresh installation, browsers other than Edge, heavy load, very large databases, GPU training, and detection quality on real traffic.
