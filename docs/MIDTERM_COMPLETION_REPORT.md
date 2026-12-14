# Mid-term completion report

For the review of the mid-term version. State of 2026-12-14.

## Summary

The mid-term version is complete and works as one application. An analyst can upload data or a capture, get predictions with explanations, work through alerts, and
document an investigation, all in the browser and on one computer. All automated tests pass.

**Three points to know before the review:**

1. Live capture was never tested on a real network card, because the Npcap driver is not installed. The replay of stored captures works and is tested.
2. All model results come from laboratory data. Quality on a real network is unknown.
3. The class Infiltration is recognised poorly (F1 0.44).

## Features

| Feature | State | Remark |
| --- | --- | --- |
| Datasets: upload, profile, schema check | Complete | |
| Scoring of files, evaluation, CSV and Parquet export | Complete | |
| Training, experiments, ensembles | Complete | |
| Model comparison, registry, deployment, rollback | Complete | |
| Explanations: SHAP, LIME, global, disagreement | Complete | Feature interactions only for XGBoost |
| Anomaly detection | Complete | Finds 12% to 19% of the test attacks at its strict limit |
| PCAP analysis and flow inspector | Complete | TCP and UDP flows are scored |
| Replay | Complete | |
| Live monitoring | **Partial** | Built, and tested with generated packets. **Blocked** for real traffic until Npcap is installed |
| Hosts, traffic, topology | Complete | Only observed facts |
| Rules, rule testing, Validation Lab | Complete | |
| Alerts, correlation, hunting, timeline | Complete | |
| Investigations, incidents, evidence | Complete | Cases can be closed, not deleted |
| Historical analysis, re-analysis | Complete | |
| Reports, retention | Complete | |
| Windows scripts | Complete | Not tested on a fresh computer |

Left out on purpose: login and accounts, system health page, IoT functions, language models, RAG, MITRE ATT&CK, external threat intelligence, Docker, Redis, Celery.

## Model results

Measured on 90,240 test rows, once per model. Details: [ML_METHODOLOGY.md](ML_METHODOLOGY.md).

| Active model | Accuracy | Macro-F1 | Benign rows flagged | Attacks found |
| --- | --- | --- | --- | --- |
| `lightgbm-class-full` (files) | 0.9597 | 0.9148 | 4.70% | 96.75% |
| `lightgbm-class-capture` (captures) | 0.9366 | 0.8402 | 6.31% | 95.76% |

No ensemble was good enough to justify its cost.

## Tests

| Check | Result |
| --- | --- |
| Backend tests | 248 passed, 0 failed |
| Browser tests | 20 passed: workflows A to N and 6 checks of all pages |
| Type check, lint, production build | No errors |
| Database structure against the code | No difference |

Details: [MIDTERM_TEST_RESULTS.md](MIDTERM_TEST_RESULTS.md).

## Speed and resources

Measured on an Intel i5-13420H with 16 GB, production build, demonstration data.

| Measure | Value |
| --- | --- |
| API answers (median) | 5 to 72 ms |
| Page visible | 0.07 to 0.27 s |
| Page with all data | 0.33 to 0.82 s |
| Memory of the API, web server and PostgreSQL, idle | 1,132 MB, 144 MB and 120 MB |
| Training the active model | 36.5 s, at most 1,118 MB |
| Models on disk | 442 MB |

## Known bugs

No open bug is known. [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) lists what the platform cannot do or what was not tested.

## Start

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1     # opens http://127.0.0.1:3000
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1 -Database
```

A new computer needs [INSTALLATION.md](INSTALLATION.md) first. The presentation is described in [MIDTERM_DEMO_GUIDE.md](MIDTERM_DEMO_GUIDE.md).

## Screenshots

| | |
| --- | --- |
| ![Command Centre](screenshots/01-command-centre.png) | ![Model comparison](screenshots/06-model-comparison.png) |
| ![Explanation of a prediction](screenshots/08-prediction-explanation.png) | ![Topology](screenshots/15-topology.png) |
| ![Alerts](screenshots/19-alerts.png) | ![Investigation](screenshots/24-investigation.png) |

All 30 are in [screenshots/](screenshots/).

## Decisions

The main choices are in [DECISIONS.md](DECISIONS.md): models are chosen on validation rows only, detectors never share a score, jobs run in their own process, and all
servers stay local.

## Next

Development stops here until the review is finished and the next stage is ordered.
