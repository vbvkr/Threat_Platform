# Development progress

Updated on 2026-12-14.

| Phase | Content | State |
| --- | --- | --- |
| 1 | Data foundation: PostgreSQL, datasets, schemas, splits, jobs | Done |
| 2 | Models, explanations, anomaly detection, captures, replay, live monitoring | Done; live capture untested on a real interface |
| 3 | Detection engine, rules, alerts, investigations, hunting, validation, reports | Done (backend) |
| 4 | Web interface | Not started |

Phase 1 left no handover documents. `DATASET_INVENTORY.md`, decision D1 and the table above describe it from its code and database.

## Phase 3 acceptance

| Requirement | State |
| --- | --- |
| Unified detection engine with separate sources | Done |
| Rule workbench: structured, versioned flow and window rules | Done |
| Rule tests without alerts; threshold comparison | Done |
| Validation Lab: labelled rows, replay, rules | Done |
| Alerts with states, deduplication and grouping | Done |
| Passive hosts and topology | Done |
| Threat hunting, saved searches, export | Done |
| Investigations, incidents, evidence, timeline | Done |
| Historical re-analysis | Done |
| Analytics and command centre | Done (backend) |
| Retention with protection and confirmation | Done |
| Reports as PDF and CSV | Done |
| Migration that preserves data | Done |
| Live detection on a real network | **Not tested: Npcap is not installed** |

## Tests

**The complete suite on the final code: 246 passed, 0 failed, 0 skipped, in 6.5 minutes (2026-12-14).**

| Part | Tests | Files |
| --- | --- | --- |
| Phase 1 and the old application | 79 | `test_cic_records.py` 3, `test_data_engine.py` 10, `test_database.py` 4, `test_jobs.py` 11, `test_legacy.py` 2, `test_schemas_and_splits.py` 8, `test_security.py` 19, `test_uploads.py` 22 |
| Phase 2 | 101 | `test_flows.py` 18, `test_ml_units.py` 24, `test_ml_api.py` 43, `test_monitoring.py` 16 |
| Phase 3 | 66 | `test_detection_units.py` 23, `test_soc.py` 43 |

Run it with `python -m pytest` inside `backend`. It uses disposable databases and folders and needs only the local PostgreSQL server.

The database `threatplatform` was migrated to `0003`. The row counts of all earlier tables were equal before and after. Records of the end-to-end
runs were removed.

## Open points

1. **Live capture.** Install Npcap from <https://npcap.com> as administrator, restart the server, and test on a network that you may inspect.
2. **Labelled captures.** None is available, so the quality of the behaviour checks and of the capture model on real traffic is unknown.
3. **SYN scans.** The capture model misses them. The built-in checks find fast ones only.
4. **Infiltration.** Test F1 is 0.44, and this class causes most false positives.
5. **Nothing is committed to Git yet.** All work of Phases 2 and 3 is in the working folder.
6. **Disk.** About 10 GB were free.

## Next: Phase 4

Start with the [requirements for the frontend](PHASE_3_HANDOVER.md#requirements-for-the-frontend). Take contracts only from
[API_REFERENCE.md](API_REFERENCE.md) and [API_EXAMPLES.md](API_EXAMPLES.md).
