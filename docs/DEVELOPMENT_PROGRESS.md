# Development progress

Updated on 2026-12-14.

| Phase | Content | State |
| --- | --- | --- |
| 1 | Data foundation: PostgreSQL, datasets, schemas, splits, jobs | Done |
| 2 | Models, explanations, anomaly detection, captures, replay, live monitoring | Done; live capture untested on a real interface |
| 3 | Detection engine, rules, alerts, investigations, hunting, validation, reports | Done (backend) |
| 4 | Web interface, integration, documentation, mid-term delivery | Done; waiting for review |

Phase 1 left no handover documents. `DATASET_INVENTORY.md`, decision D1 and the table above describe it from its code and database.

## Current state

- The mid-term version is complete. See [MIDTERM_COMPLETION_REPORT.md](MIDTERM_COMPLETION_REPORT.md) and [PHASE_4_HANDOVER.md](PHASE_4_HANDOVER.md).
- **The next stage needs a separate order.** Do not start end-term work (language models, RAG, MITRE ATT&CK, threat intelligence, accounts, agents).

## Tests

248 backend tests and 20 browser tests passed on the final code. [MIDTERM_TEST_RESULTS.md](MIDTERM_TEST_RESULTS.md) has the details,
[TESTING.md](TESTING.md) the commands.

## Open points

1. **Live capture.** Install Npcap from <https://npcap.com> as administrator, restart the API, and test on a network that you may inspect.
2. **Labelled captures.** None is available, so the quality of the behaviour checks and of the capture model on real traffic is unknown.
3. **SYN scans and password guessing.** The capture model misses SYN scans, and it missed the password guessing of the demonstration capture.
4. **Infiltration.** Test F1 is 0.44, and this class causes most false positives.
5. **Fresh installation.** `setup.ps1` was never run on another computer.
6. **Disk.** About 7 GB were free.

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
