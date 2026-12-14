# Phase 2 handover: machine learning, explanations and network detection

State on 2026-12-14. Every number here was measured on the development computer. The complete result tables are in
[PHASE_2_RESULTS.md](PHASE_2_RESULTS.md), generated from the database. Phase 3 is described in
[PHASE_3_HANDOVER.md](PHASE_3_HANDOVER.md), all endpoints in [API_REFERENCE.md](API_REFERENCE.md).

## Summary

- 27 models are trained and registered: 21 classifiers (3 of them ensembles) and 6 anomaly detectors.
- LightGBM is the best validated single model: macro-F1 0.8901 on validation rows and 0.9148 on test rows.
- The capture model uses 36 of 52 features and is weaker: macro-F1 0.8402 on test rows.
- Packet capture analysis, offline replay and the live pipeline work. **Live capture from a real network interface was never
  tested**, because Npcap is not installed on this computer.
- **The capture model does not recognise TCP SYN scans.** The behaviour checks of Phase 3 do.

## Models implemented

| Family | Algorithms |
| --- | --- |
| Boosted trees | XGBoost, LightGBM, CatBoost |
| Other classifiers | Random Forest, Extra Trees, logistic regression, MLP |
| Ensembles | Soft voting, weighted voting, stacking |
| Anomaly detectors | Isolation Forest, Local Outlier Factor (novelty mode), One-Class SVM |

Targets: `class` (8 classes), `binary` (benign or attack) and `label` (33 labels).
Feature sets: `full` (52) and `capture` (36).

### Best validated model and active models

| Slot | Model | Validation | Test |
| --- | --- | --- | --- |
| `flow-classifier` | lightgbm-class-full v1 | macro-F1 0.8901 | macro-F1 0.9148, accuracy 0.9597, benign false positives 4.70%, attacks detected 96.75% |
| `capture-classifier` | lightgbm-class-capture v1 | macro-F1 0.8248 | macro-F1 0.8402, accuracy 0.9366, benign false positives 6.31%, attacks detected 95.76% |
| `flow-anomaly` | local-outlier-factor-full v1 | ROC-AUC 0.8693 | ROC-AUC 0.8714, 19.3% of attacks at 1.12% benign false positives |
| `capture-anomaly` | isolation-forest-capture v1 | ROC-AUC 0.8759 | ROC-AUC 0.8797, 11.8% of attacks at 0.83% benign false positives |

Weighted and soft voting scored up to 0.003 higher on validation rows. That is below the margin of 0.005 that was fixed beforehand
(decision D10), so a single model stayed in use.

On the real class balance (78% benign) the precision of attack predictions falls to 0.852 for the full model and 0.809 for the
capture model. The binary models raise far fewer false alarms (test FPR 0.54% for LightGBM and XGBoost) but name no attack class.

## Actual training configurations

Common to all classifiers: seed 42, all 419,807 training rows, holdout validation, square-root balanced class weights, up to 6
threads, CPU only. Temperature scaling is tried on half of the validation rows and kept only if it lowers the calibration error
on the other half. It was rejected for lightgbm-class-full and accepted for lightgbm-class-capture (temperature 0.9754).
Trees read the standard transform; logistic regression, the MLP and the detectors read the signed-log transform.
These settings won a pilot on 60,045 training rows, scored on validation rows.

The files are `storage/models/<id>/model.joblib`. Their full SHA-256 is in the database and checked before every load.

| Model | Id (folder in storage/models) | SHA-256 starts | Settings |
| --- | --- | --- | --- |
| xgboost-class-full v1 | `3a148c0e-cc11-4beb-9c42-48b80d416c7e` | db86b6528561 | colsample_bytree=0.8, device=cpu, learning_rate=0.1, max_bin=256, max_depth=6, min_child_weight=1.0, n_estimators=300, reg_lambda=1.0, subsample=0.8 |
| lightgbm-class-full v1 | `6ee4b4fc-dbaa-461b-bfaf-9db208d52309` | f644487af84a | colsample_bytree=0.8, learning_rate=0.1, min_child_samples=20, n_estimators=300, num_leaves=31, reg_lambda=1.0, subsample=0.8 |
| catboost-class-full v1 | `924a4ae9-c382-4564-bf9b-04331548a598` | 2530d37fa3d8 | depth=8, device=cpu, iterations=300, l2_leaf_reg=3.0, learning_rate=0.15 |
| random-forest-class-full v1 | `eb0ffd8e-dd7d-4804-802d-95787b861f80` | 46279e514887 | max_depth=25, max_features=0.3, min_samples_leaf=1, n_estimators=150 |
| extra-trees-class-full v1 | `9245ee51-3410-4890-8906-13194c2aca17` | 1db4e8c63b72 | max_depth=25, max_features=0.6, min_samples_leaf=3, n_estimators=150 |
| logistic-regression-class-full v1 | `25bfceba-2fa8-4759-ad3d-df44e450f6ea` | 3550297a131e | C=1.0, max_iter=300 |
| mlp-class-full v1 | `f30701b3-8567-4fc1-a79e-c02e1e8ad252` | 9cc3e96d710b | alpha=0.001, batch_size=512, epochs=30, hidden_layers=[256, 128], learning_rate=0.001 |
| xgboost-binary-full v1 | `0b285b73-34fd-44ff-b03d-0fc0c561670e` | 209d32e360d3 | colsample_bytree=0.8, device=cpu, learning_rate=0.1, max_bin=256, max_depth=6, min_child_weight=1.0, n_estimators=300, reg_lambda=1.0, subsample=0.8 |
| lightgbm-binary-full v1 | `956f799e-1cbd-4555-a696-2f06893c17c9` | ed2356032050 | colsample_bytree=0.8, learning_rate=0.1, min_child_samples=20, n_estimators=300, num_leaves=31, reg_lambda=1.0, subsample=0.8 |
| catboost-binary-full v1 | `41fb0f9b-d0b5-4516-8c3e-9dca6c699f15` | 6a0bcf0bd649 | depth=8, device=cpu, iterations=300, l2_leaf_reg=3.0, learning_rate=0.15 |
| random-forest-binary-full v1 | `2c5e03c5-5950-4c40-b86a-1f12e0bacc1a` | 032a81ff10d0 | max_depth=25, max_features=0.3, min_samples_leaf=1, n_estimators=150 |
| extra-trees-binary-full v1 | `5d72404d-cf3d-4a5a-b321-5cbbf3e2c8d5` | 8ee605fff1cc | max_depth=25, max_features=0.6, min_samples_leaf=3, n_estimators=150 |
| logistic-regression-binary-full v1 | `03aa9610-4ba4-4334-a63f-ec7d4fbcd0e3` | 5d417a891db2 | C=1.0, max_iter=300 |
| mlp-binary-full v1 | `b7d41b3c-47b3-487c-bc53-7e2caafbeaea` | c68d509388e1 | alpha=0.001, batch_size=512, epochs=30, hidden_layers=[256, 128], learning_rate=0.001 |
| soft-voting-class-full v1 | `863e2d33-2ea6-46e0-80ff-ad66cbaccef5` | 93c5ebd67007 | method=soft_voting |
| weighted-voting-class-full v1 | `43980952-9024-44af-8519-0b92e9d55280` | 0f02089e88a2 | method=weighted_voting |
| stacking-class-full v1 | `41208444-7475-44d6-82a2-306d38be157f` | 3ea272c43798 | method=stacking |
| lightgbm-label-full v1 | `259569e0-9a43-463e-bd7e-beaf65b5a29c` | cbcdf683deaf | colsample_bytree=0.8, learning_rate=0.1, min_child_samples=20, n_estimators=300, num_leaves=31, reg_lambda=1.0, subsample=0.8 |
| lightgbm-class-capture v1 | `876875b9-3a84-49c3-ad45-cb0d755398dc` | eb8060a9b1ea | colsample_bytree=0.8, learning_rate=0.1, min_child_samples=20, n_estimators=300, num_leaves=31, reg_lambda=1.0, subsample=0.8 |
| xgboost-class-capture v1 | `cab45dc0-3de3-400d-82be-37f36d855a73` | 9bc34c449572 | colsample_bytree=0.8, device=cpu, learning_rate=0.1, max_bin=256, max_depth=6, min_child_weight=1.0, n_estimators=300, reg_lambda=1.0, subsample=0.8 |
| random-forest-class-capture v1 | `26a6bad1-0fb1-405a-a850-b0237476c2d2` | 2c1ab2eded17 | max_depth=25, max_features=0.3, min_samples_leaf=1, n_estimators=150 |
| isolation-forest-full v1 | `7df738b1-de56-442b-b5bf-a6326b49f242` | 0b08e3545dce | max_samples=1024, n_estimators=200, reference_rows=50000 |
| local-outlier-factor-full v1 | `6e08a624-da89-46ee-b10e-2375b344c4d4` | 5cf7268ba32b | n_neighbors=20, reference_rows=10000 |
| one-class-svm-full v1 | `e31c1b8a-d4da-46ab-8b9d-c87eaa698100` | 305fb7a8c3f9 | nu=0.01, reference_rows=5000 |
| isolation-forest-capture v1 | `89579637-0d44-4028-808b-7983a58198b9` | b19f6a8fc51d | max_samples=1024, n_estimators=200, reference_rows=50000 |
| local-outlier-factor-capture v1 | `11b93382-abd4-445c-9b83-ef8ed0970c20` | aedfd8ce81c5 | n_neighbors=20, reference_rows=10000 |
| one-class-svm-capture v1 | `f4196f37-b984-4ce9-a0e0-7843bb5864d2` | e50f4851f58a | nu=0.01, reference_rows=5000 |

The ensembles combine lightgbm-class-full, xgboost-class-full and random-forest-class-full. The exact configuration of every run,
including all pilots, is returned by `GET /ml/training-runs/{id}`.

## Dataset split

Split `bc3030eb-ce91-403d-b71a-411db80873b5`, strategy `label_blocked`, seed 20261214, files in `storage/splits`.

| Part | Rows | Use |
| --- | --- | --- |
| train | 419,807 | Fitting, including medians and scaling |
| validation | 89,952 | All choices: settings, calibration, thresholds, active models |
| test | 90,240 | One evaluation per registered model, enforced by a database index |

- Half of each part is benign. The collection itself is 78% benign, so results are also reported for the natural balance.
- Each label is cut into contiguous blocks of at most 2,000 rows, and whole blocks go to one part. The dataset has no time or source column, so a
  split by time is impossible.
- 310 repeated rows and 14 rows with conflicting labels were removed.
- 14.8% of the test rows equal a training row after rounding to 3 significant digits. Macro-F1 without them is unchanged for the
  active full model (0.9148).

[DATASET_INVENTORY.md](DATASET_INVENTORY.md) lists rows per label.

## Feature schemas

| Schema | Features | Content hash |
| --- | --- | --- |
| `cic-flow-features` v1 | 52: the numeric columns without 5 exact copies of other columns | 47e0155a0958 |
| `cic-capture-features` v1 | 36: those that the extractor reproduces with evidence | cd2a20ce340f |
| `legacy-synthetic-flow` v1 | 28: the old Streamlit model, unrelated to CIC | 5beb2f79eeca |

`GET /feature-schemas/{id}` returns names, types and units in order. `app/ml/features.py` defines every feature.

## Model registry

- A training run creates an immutable *candidate* version. `register` verifies its artifact, `activate` puts it into its slot and
  `rollback` returns to the previous one. Activation history is kept.
- A version stores its classes, label mapping, preprocessing, hyperparameters, split, feature schema, library versions, resource
  use and artifact hash.
- Only files written by this platform can be loaded. There is no endpoint for uploading models.
- Hyperparameters are typed and bounded (`GET /ml/algorithms`). Unknown fields are rejected.

## Explanations

| Method | Scope | Details |
| --- | --- | --- |
| SHAP | One prediction | TreeExplainer, LinearExplainer, or a sampled PermutationExplainer for the MLP and ensembles |
| LIME | One prediction | 2,000 samples around the flow; reports its fidelity (R²) |
| Global SHAP | Model | 400 rows, per class and overall |
| Permutation importance | Model | 5,000 rows |
| Feature interactions | Model | 50 rows, **XGBoost only** |
| Disagreement | Model or prediction | Where other registered models decide differently |

Results are cached and name their method and output space: log-odds for boosted trees, probability for forests. They describe how a
model used its inputs. They are not proof of malicious intent, and the interface must say so (field `caution`). Measured on the running server: SHAP 1.6 s,
LIME 0.15 s.

## Anomaly detection

Detectors are fitted on benign training rows only: 50,000 for Isolation Forest, 10,000 for LOF and 5,000 for the SVM. The threshold is the 0.99
quantile of benign validation scores, a target of 1% false positives. Scores are stored separately from class probabilities, with the
threshold and the most unusual features. A score is not a probability, and unusual does not mean malicious.

## PCAP feature compatibility

36 features are *confirmed* by arithmetic identities on the training rows and are used. The other 16 are left out:

| Features | Status | Reason |
| --- | --- | --- |
| Fwd PSH Flags, SYN Flag Count, URG Flag Count | unreliable | The dataset's counting rule is unknown (SYN is set in 4% of TCP flows) |
| Fwd/Bwd Header Length, Fwd Seg Size Min | unreliable | Corrupt in part of the dataset |
| Init Fwd/Bwd Win Bytes | probable | Cannot be confirmed from the rows; reflects the test computers |
| Active and Idle (8 features) | probable | The rule for active periods cannot be tested |

The full matrix with formulas and measured agreement is in [PHASE_2_RESULTS.md](PHASE_2_RESULTS.md#packet-capture-feature-compatibility) and at
`GET /captures/feature-compatibility`. The original CIC captures are not available here, so extracted flows were never compared
with dataset rows. The identities confirm the definitions, not full equality with the original tool.

## Live monitoring results

- `GET /monitoring/availability` reports on this computer: Npcap missing, not administrator, capture unavailable. Starting a live
  session is refused with the reason.
- The pipeline behind the capture (queue, flow builder, scoring, storage, WebSocket, stop, limits) was tested with generated packets in
  `tests/test_monitoring.py`.
- Never tested: a real network card, packet loss under real load, long sessions.
- A live session needs `authorised: true` and an explicit start. It ends by itself after at most 24 hours. It never sends packets.
- Flows that close early, have one packet or no duration are stored but not scored (`not_scored_reason`).

## Replay

`POST /monitoring/replays` processes a stored capture again as a job, at original or other speed, or as fast as possible. Packets are
read from the file and never sent to a network. A replay has its own session and flows, and gave the same flow hash (`flows_sha256`) as
the original analysis.

## APIs

Groups below `/api/v1`: `/ml` (algorithms, training, ensembles, models, deployments, comparison), `/inference` (single, batch, files, runs,
predictions, feedback), `/explanations`, `/anomalies`, `/performance`, `/captures`, `/flows`, `/monitoring`, and the WebSocket
`/monitoring/sessions/{id}/updates`. Phase 1 provides `/datasets`, `/feature-schemas`, `/preprocessing-configs`, `/splits` and
`/jobs`. Parameters, bodies and answers are in [API_REFERENCE.md](API_REFERENCE.md).

## Database migration

`0002_phase2_ml_and_network` adds `training_runs`, `model_versions`, `model_evaluations`, `model_deployments`, `inference_runs`,
`predictions`, `prediction_feedback`, `explanations`, `anomaly_results`, `captures`, `monitoring_sessions` and `network_flows`.
Existing rows were counted before and after and did not change. [ARCHITECTURE.md](ARCHITECTURE.md) describes the tables.

## Tests

Phase 2 added `test_flows.py`, `test_ml_units.py`, `test_ml_api.py` and `test_monitoring.py`. They cover the flow definitions, leakage,
training, registry, inference, explanations, detectors, captures, replay and live processing. The current result of the complete
suite is in [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md#tests).

An end-to-end run on the real server with the active models also passed: capture upload, scoring, explanation, replay and rejection of a
foreign WebSocket origin.

## Resource usage

Hardware: Intel i5-13420H, 16 GB RAM, RTX 4050 (not used), Windows 11. The specification names other hardware.

| Work | Time | Peak memory |
| --- | --- | --- |
| lightgbm-class-full, fit | 36.5 s | 1,118 MB |
| lightgbm-class-capture, fit | 29.4 s | 894 MB |
| lightgbm-label-full, fit | 134 s | 1,293 MB |
| stacking-class-full, fit (slowest) | 382 s | 2,317 MB |
| Predict one row, active full model | 6.7 ms | |
| Predict many rows, active full model | 34,454 rows/s | |

Disk: models 442 MB, splits 74 MB, dataset 1.03 GB. Jobs are limited to 4 GB and one hour, one at a time.

## Reproduce training and inference

PowerShell, from the repository root, with `datasets\cic-collection.parquet` in place. In an existing installation the benchmark finds
finished steps by their configuration and skips them.

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.\scripts\db.ps1 init        # first time only; creates .env
.\scripts\db.ps1 start
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m app.cli register-primary
..\.venv\Scripts\python.exe -m app.cli split-primary
..\.venv\Scripts\python.exe -m app.benchmark pilot full ensemble labels capture anomaly test activate
..\.venv\Scripts\python.exe -m app.report
```

The benchmark only continues existing runs of the same split. A new database gets new ids, so results must be compared by name. Small
differences are possible with other library versions or thread counts.

Train one model through the API (server running):

```powershell
$api = "http://127.0.0.1:8000/api/v1"
$body = @{ name = "my-lightgbm"; algorithm = "lightgbm"; split_id = "bc3030eb-ce91-403d-b71a-411db80873b5"; target = "class"
           feature_set = "full"; hyperparameters = @{ num_leaves = 31; learning_rate = 0.1 } } | ConvertTo-Json
$run = Invoke-RestMethod "$api/ml/training-runs" -Method Post -ContentType application/json -Body $body
Invoke-RestMethod "$api/ml/training-runs/$($run.id)"
```

Inference on a capture and on a registered dataset:

```powershell
curl.exe -F "file=@traffic.pcap" "$api/captures"
Invoke-RestMethod "$api/flows?capture_id=<capture id>"
Invoke-RestMethod "$api/inference/datasets" -Method Post -ContentType application/json -Body '{"dataset_id": "<dataset id>"}'
```

## Known limitations

- The dataset comes from laboratory networks. Quality on other networks is unknown.
- **Infiltration is unreliable**: test F1 0.44. It causes 2,063 of the 2,115 benign false positives of the active full model.
- **SYN scans are predicted as Benign by the capture model.** Such flows have one empty packet each way, and the training rows contain 7,551 benign
  flows of this shape against 283 scans. A single flow cannot settle this.
- Port scan predictions of the capture model have a precision of 0.52.
- DoS-Heartbleed (2 test rows) and Webattack-SQLi (16) have too few rows for a conclusion.
- The MLP and logistic regression stopped at their iteration limits, so their results may understate them.
- The anomaly detectors find few attacks at their strict threshold. They add observations and do not replace the classifier.
- Only TCP and UDP flows are scored.
- GPU training is available as an option but was not used for these results.

## Dependencies for Phase 3

Phase 3 used the following. All of it exists: stored flows with addresses, predictions linked to flows, anomaly results, the job system, `flow_pipeline.py` as the
single place where flows are stored, and the model registry. Phase 3 removed the unused column `anomaly_results.investigation_id`,
which Phase 2 had reserved, because investigations link alerts and flows instead.
