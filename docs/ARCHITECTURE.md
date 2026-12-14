# Architecture

## Overview

```
HTTP / WebSocket  ->  app/api/v1  ->  app/services  ->  PostgreSQL + storage/
                                          |
                                     jobs table
                                          |
              app/workers/manager.py  (thread in the API process, one job at a time)
                                          |
              python -m app.workers.run_job  (one subprocess per job)
                                          |
                  app/data, app/ml, app/network, app/detection
```

The job manager starts each job in its own process, so a crash, a memory limit (4 GB) or a cancellation never
affects the API. Live capture is the exception: it runs in a thread of the API process, because it must react at once.

## Modules (backend/app)

| Module | Responsibility |
| --- | --- |
| `data/` | Readers, profiling, splits and the Phase 1 preprocessing |
| `ml/features.py` | The definition of each feature, the evidence test, and the capture feature set |
| `ml/pipeline.py` | `InputPipeline` (the transformation shared by training and inference) and the saved bundles |
| `ml/algorithms.py` | Supported algorithms with typed, bounded hyperparameters |
| `ml/training.py` | Training, calibration, cross-validation and ensembles |
| `ml/metrics.py` | Metric definitions and calculation |
| `ml/anomaly.py` | Detectors, thresholds and comparison with the benign reference |
| `ml/explain.py` | SHAP, LIME, permutation importance, interactions, disagreement |
| `ml/artifacts.py` | Saving, hash verification, loading and caching of model files |
| `network/packets.py` | PCAP and PCAPNG reading, header decoding, packet dissection |
| `network/flows.py` | Bidirectional flows with CICFlowMeter semantics |
| `network/capture.py` | Npcap availability, interfaces and the live packet source |
| `network/compatibility.py` | The feature compatibility matrix |
| `services/registry.py` | Model versions, registration, activation and rollback |
| `services/inference.py` | Single, batch and file predictions; label evaluation; training overlap |
| `services/flow_pipeline.py` | Packets to flows to scores: shared by capture analysis, replay and live monitoring |
| `services/monitoring.py` | Start and stop of live sessions |
| `workers/ml_handlers.py` | Job bodies of Phase 2 |
| `network/identity.py` | MAC addresses and names that packets state themselves |
| `detection/conditions.py` | The condition language of rules and hunting: checking, evaluation on data frames, SQL |
| `detection/flowframe.py` | Stored flows as data frames, and the fields that rules may use |
| `detection/rules.py` | Flow and window rules and their evaluation |
| `detection/builtin.py`, `policy.py` | Built-in checks; severity, alert and grouping policy |
| `detection/engine.py` | Detections, alerts and groups of one capture, session or replay |
| `services/rules.py`, `alerts.py`, `cases.py` | Rule workbench, alert states, investigations and incidents |
| `services/activity.py`, `timeline.py` | Recorded analyst actions and the combined timeline |
| `services/assets.py`, `topology.py`, `hunting.py` | Hosts, graph and structured search |
| `services/validation.py`, `reanalysis.py` | Validation Lab and repeated scoring with comparison |
| `services/analytics.py`, `retention.py`, `reports.py` | Statistics, controlled removal, PDF and CSV |
| `api_reference.py` | Generates `docs/API_REFERENCE.md` from the running code |
| `benchmark.py`, `report.py` | Reproducible benchmark and the generated results document |

The original `/api` routes (`backend/routes`, `backend/services`) still serve the Streamlit interface with the old
synthetic-data model. They do not use the new registry.

## Data model added in Phase 2 (migration 0002)

| Table | Content |
| --- | --- |
| `training_runs` | Exact configuration, linked job, validation results |
| `model_versions` | Registry entry: classes, label mapping, preprocessing, hyperparameters, artifact, schema, split |
| `model_evaluations` | Metrics per model and subset. A unique index allows one validation and one test result |
| `model_deployments` | Activation history per slot. A unique index allows one active model per slot |
| `inference_runs` | One use of a model, with totals over all rows |
| `predictions` | Stored predictions with probabilities and the exact input values |
| `prediction_feedback` | Analyst verdicts |
| `explanations` | Cached explanations, unique per model, method, input and parameters |
| `anomaly_results` | Score, threshold, detector, observations |
| `captures` | Uploaded files and their analysis |
| `monitoring_sessions` | Live sessions and replays |
| `network_flows` | Extracted flows; `session_id` is null for the original analysis of a capture |

## Detection flow (Phase 3)

```
packets -> flow builder -> flows stored -> predictions and anomaly scores
                                |
                         DetectionEngine.flows     model, anomaly and flow-rule detections
                         DetectionEngine.windows   window rules and built-in checks
                                |
                     detections (unique fingerprint) -> alerts -> alert groups
```

`services/flow_pipeline.py` calls the engine after each stored batch of flows, in a separate transaction. Live sessions evaluate windows every 5 seconds.
Captures evaluate them at the end. Replays run the same code with `creates_alerts = false`.

## Data model added in Phase 3 (migration 0003)

| Table | Content |
| --- | --- |
| `detection_rules`, `detection_rule_versions` | Rule state, and immutable definitions |
| `detection_runs`, `rule_executions` | One engine pass or rule test, with its configuration and counts per rule |
| `detection_events`, `detection_flows` | Detections with evidence, and their supporting flows (at most 200 linked) |
| `alerts`, `alert_groups` | One alert per detection; groups by context, detector, type and address pair |
| `hosts`, `host_observations` | Addresses per capture or live session; MAC addresses and names with their protocol |
| `cases` and `case_*` | Investigations and incidents with notes, findings, evidence and links |
| `activity_events` | History of alerts, rules, cases and retention |
| `saved_searches`, `search_executions` | Hunting |
| `validation_runs`, `validation_results` | Validation Lab |
| `historical_analyses` | Re-analysis and comparison |
| `retention_policies`, `retention_runs` | Policies and what was removed |
| `reports` | Generated files with the model and rule versions they used |

The old table `investigations` belongs to the Streamlit application (`/api/investigations`). The new investigations are in `cases`.

## Model life cycle

1. `POST /ml/training-runs` validates the configuration and queues a job.
2. The job trains, evaluates on validation rows and stores a new version as a *candidate*.
3. `register` verifies the artifact. `test-evaluation` scores the test rows, once.
4. `activate` puts the model into its slot. `rollback` returns to the one before.

| Slot | Used for |
| --- | --- |
| `flow-classifier` | Records and files with all 52 features |
| `capture-classifier` | Flows from captures, replay and live monitoring (36 features) |
| `flow-anomaly`, `capture-anomaly` | The same two inputs, scored by a detector |

## Storage (`storage/`, not in Git)

`models/<model id>/model.joblib`, `splits/<job id>/`, `processed/inference/<run id>.parquet`, `pcap/<id>/`,
`logs/jobs/<job id>.log`, `backups/`, `evidence/<id>/` (read-only files), `reports/`, `archive/` (retention).
