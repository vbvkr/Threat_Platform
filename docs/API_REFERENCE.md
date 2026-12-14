# API reference

Generated from the running code by `python -m app.api_reference`. Do not edit by hand.

- `*` marks a required parameter or field. `| null` means that the value can be missing, and the description says why.
- Answers of type `Page[...]` are `{items, total, page, page_size, pages}`. They accept `page`, `page_size` (at most 200), `sort` and `order`. An unknown
  `sort` is answered with code `invalid_sort` and the allowed columns in `details.allowed`.
- Every error returns `{"error": {"code", "message", "details", "request_id"}}`. Show `message`; decide by `code`.
- Answers of type `object` have no fixed schema here. `API_EXAMPLES.md` shows recorded answers of them.
- Times are UTC in ISO 8601. Time parameters need an offset, for example `2026-01-31T10:00:00Z`.

## Datasets

### `POST /api/v1/datasets/uploads`

Upload a CSV or Parquet file.

Stores the file after structural checks and queues full validation and profiling.

Body (multipart/form-data): [Body_upload_dataset_api_v1_datasets_uploads_post](#body_upload_dataset_api_v1_datasets_uploads_post)

Returns 202: [DatasetAccepted](#datasetaccepted)

### `POST /api/v1/datasets/register`

Register a file from the datasets folder.

Body (application/json): [DatasetRegister](#datasetregister)

Returns 202: [JobOut](#jobout)

### `GET /api/v1/datasets`

List datasets and upload history.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind` | query | `primary` \| `uploaded` \| `registered` \| null |  |
| `status` | query | `pending` \| `processing` \| `ready` \| `failed` \| null |  |
| `format` | query | `csv` \| `parquet` \| null |  |
| `search` | query | string \| null | Text in the dataset name; max length 200 |
| `archived` | query | boolean | default `False` |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_DatasetOut_](#page_datasetout_)

### `GET /api/v1/datasets/{dataset_id}`

Read Dataset.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Returns 200: [DatasetOut](#datasetout)

### `DELETE /api/v1/datasets/{dataset_id}`

Delete an uploaded dataset and its files.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Returns 204: no JSON content (empty answer or file)

### `POST /api/v1/datasets/{dataset_id}/archive`

Archive Dataset.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Returns 200: [DatasetOut](#datasetout)

### `POST /api/v1/datasets/{dataset_id}/restore`

Restore Dataset.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Returns 200: [DatasetOut](#datasetout)

### `GET /api/v1/datasets/{dataset_id}/versions`

List Versions.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Returns 200: list of [VersionOut](#versionout)

### `POST /api/v1/datasets/{dataset_id}/versions`

Upload Version.

Adds a new file version to an uploaded dataset. Earlier versions are kept.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Body (multipart/form-data): [Body_upload_version_api_v1_datasets__dataset_id__versions_post](#body_upload_version_api_v1_datasets__dataset_id__versions_post)

Returns 202: [DatasetAccepted](#datasetaccepted)

### `GET /api/v1/datasets/{dataset_id}/schema`

Read Schema.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |
| `version` | query | integer \| null | Defaults to the latest version; min 1 |

Returns 200: [SchemaView](#schemaview)

### `GET /api/v1/datasets/{dataset_id}/preview`

Read Preview.

Real rows in file order. NaN and infinity are returned as text because JSON has no such numbers.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |
| `version` | query | integer \| null | Defaults to the latest version; min 1 |
| `offset` | query | integer | min 0; max 100000; default `0` |
| `limit` | query | integer | min 1; max 200; default `50` |

Returns 200: [PreviewOut](#previewout)

### `GET /api/v1/datasets/{dataset_id}/profile`

Read Profile.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |
| `version` | query | integer \| null | Defaults to the latest version; min 1 |

Returns 200: [ProfileOut](#profileout)

### `POST /api/v1/datasets/{dataset_id}/profile`

Run Profile.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |
| `version` | query | integer \| null | Defaults to the latest version; min 1 |

Returns 202: [JobOut](#jobout)

### `POST /api/v1/datasets/{dataset_id}/compatibility`

Check Compatibility.

Compares a profiled dataset with a registered feature schema and stores the result.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |
| `version` | query | integer \| null | Defaults to the latest version; min 1 |

Body (application/json): [CompatibilityRequest](#compatibilityrequest)

Returns 200: [CompatibilityOut](#compatibilityout)

### `GET /api/v1/datasets/{dataset_id}/compatibility`

List Compatibility.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Returns 200: list of [CompatibilityOut](#compatibilityout)

### `POST /api/v1/datasets/{dataset_id}/splits`

Build a reproducible split.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |
| `version` | query | integer \| null | Defaults to the latest version; min 1 |

Body (application/json): [SplitRequest](#splitrequest)

Returns 202: [JobOut](#jobout)

### `GET /api/v1/datasets/{dataset_id}/splits`

List Splits.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `dataset_id`* | path | string (uuid) |  |

Returns 200: list of [SplitOut](#splitout)

## Schemas and preprocessing

### `GET /api/v1/feature-schemas`

List Schemas.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `name` | query | string \| null | max length 100 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_FeatureSchemaSummary_](#page_featureschemasummary_)

### `POST /api/v1/feature-schemas`

Create Schema.

Creates the next version, or returns the existing one (200) when the content is identical.

Body (application/json): [FeatureSchemaIn](#featureschemain)

Returns 201: [FeatureSchemaOut](#featureschemaout)

### `GET /api/v1/feature-schemas/{schema_id}`

Read Schema.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `schema_id`* | path | string (uuid) |  |

Returns 200: [FeatureSchemaOut](#featureschemaout)

### `GET /api/v1/preprocessing-configs`

List Configs.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `name` | query | string \| null | max length 100 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ConfigOut_](#page_configout_)

### `POST /api/v1/preprocessing-configs`

Create Config.

Body (application/json): [ConfigIn](#configin)

Returns 201: [ConfigOut](#configout)

### `GET /api/v1/splits/{split_id}`

Read Split.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `split_id`* | path | string (uuid) |  |

Returns 200: [SplitOut](#splitout)

### `POST /api/v1/splits/{split_id}/verify`

Verify.

Re-checks file hashes, row uniqueness and separation of the stored split.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `split_id`* | path | string (uuid) |  |

Returns 200: [SplitVerification](#splitverification)

## Jobs

### `GET /api/v1/jobs`

List Jobs.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `status` | query | `pending` \| `running` \| `completed` \| `failed` \| `cancelled` \| null |  |
| `type` | query | string \| null | max length 50 |
| `dataset_id` | query | string (uuid) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_JobOut_](#page_jobout_)

### `GET /api/v1/jobs/{job_id}`

Read Job.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `job_id`* | path | string (uuid) |  |

Returns 200: [JobOut](#jobout)

### `POST /api/v1/jobs/{job_id}/cancel`

Cancel Job.

Pending jobs stop at once. Running jobs stop at their next checkpoint, or are ended after ten seconds.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `job_id`* | path | string (uuid) |  |

Returns 200: [JobOut](#jobout)

## Machine learning

### `GET /api/v1/ml/algorithms`

Supported algorithms with defaults and limits.

Everything a training form needs. Options that are not listed here are not supported.

Returns 200: object

### `POST /api/v1/ml/training-runs/validate`

Check a configuration without starting it.

Returns the configuration with every default filled in.

Body (application/json): [TrainingConfig](#trainingconfig)

Returns 200: [TrainingConfig](#trainingconfig)

### `POST /api/v1/ml/training-runs`

Train a classifier.

Queues one training job. Jobs run one at a time; follow and cancel them through /jobs.

Body (application/json): [TrainingConfig](#trainingconfig)

Returns 202: [TrainingRunOut](#trainingrunout)

### `GET /api/v1/ml/training-runs`

List Runs.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `algorithm` | query | string \| null | max length 40 |
| `target` | query | `binary` \| `class` \| `label` \| `anomaly` \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_TrainingRunSummary_](#page_trainingrunsummary_)

### `POST /api/v1/ml/ensembles`

Combine trained classifiers.

Body (application/json): [EnsembleConfig](#ensembleconfig)

Returns 202: [TrainingRunOut](#trainingrunout)

### `GET /api/v1/ml/training-runs/{run_id}`

Read Run.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: [TrainingRunOut](#trainingrunout)

### `POST /api/v1/ml/training-runs/{run_id}/cancel`

Cancel Run.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: [JobOut](#jobout)

### `GET /api/v1/ml/training-runs/{run_id}/logs`

Read Logs.

The end of the worker's log file.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: [LogOut](#logout)

### `GET /api/v1/ml/models`

Model registry.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind` | query | `classifier` \| `ensemble` \| `anomaly` \| null |  |
| `target` | query | `binary` \| `class` \| `label` \| `anomaly` \| null |  |
| `feature_set` | query | `full` \| `capture` \| null |  |
| `registered` | query | boolean \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ModelSummary_](#page_modelsummary_)

### `GET /api/v1/ml/models/{model_id}`

Read Model.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `model_id`* | path | string (uuid) |  |

Returns 200: [ModelOut](#modelout)

### `POST /api/v1/ml/models/{model_id}/register`

Register Model.

Accepts a trained candidate after its artifact has been verified and loaded.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `model_id`* | path | string (uuid) |  |

Returns 200: [ModelOut](#modelout)

### `POST /api/v1/ml/models/{model_id}/test-evaluation`

Evaluate On Test.

Scores the held-out test rows. This is possible once per model, so the test set cannot guide tuning.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `model_id`* | path | string (uuid) |  |

Returns 202: [JobOut](#jobout)

### `GET /api/v1/ml/models/{model_id}/evaluations`

List Evaluations.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `model_id`* | path | string (uuid) |  |
| `subset` | query | `validation` \| `test` \| `dataset` \| null |  |

Returns 200: list of [EvaluationOut](#evaluationout)

### `POST /api/v1/ml/models/{model_id}/activate`

Activate Model.

Uses a registered model for new predictions. The slot follows from its kind and feature set.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `model_id`* | path | string (uuid) |  |

Returns 200: [DeploymentOut](#deploymentout)

### `GET /api/v1/ml/deployments`

Active model per slot.

Returns 200: object of [DeploymentOut](#deploymentout) \| null

### `GET /api/v1/ml/deployments/{slot}/history`

Deployment History.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `slot`* | path | string |  |

Returns 200: list of [DeploymentOut](#deploymentout)

### `POST /api/v1/ml/deployments/{slot}/rollback`

Rollback Deployment.

Returns to the model that was active before the current one.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `slot`* | path | string |  |

Returns 200: [DeploymentOut](#deploymentout)

### `GET /api/v1/ml/comparison`

Measured results side by side, ready for charts.

Only models with the same split, target and feature set are compared, because others answer a different question.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `split_id`* | query | string (uuid) |  |
| `target` | query | `binary` \| `class` \| `label` | default `class` |
| `feature_set` | query | `full` \| `capture` | default `full` |
| `subset` | query | `validation` \| `test` | default `test` |
| `registered_only` | query | boolean | default `True` |

Returns 200: object

## Inference

### `POST /api/v1/inference/single`

Predict Single.

Every feature name of the model's schema is required. A null value is imputed and listed in the answer.

Body (application/json): [RecordIn](#recordin)

Returns 201: [PredictionsOut](#predictionsout)

### `POST /api/v1/inference/batch`

Predict Batch.

Body (application/json): [BatchIn](#batchin)

Returns 201: [PredictionsOut](#predictionsout)

### `POST /api/v1/inference/datasets`

Predict a stored CSV or Parquet file.

Queues a job. Provided labels are evaluated, and overlap with the training data is reported.

Body (application/json): [DatasetRunIn](#datasetrunin)

Returns 202: [InferenceRunOut](#inferencerunout)

### `GET /api/v1/inference/runs`

Processing history.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `source` | query | `single` \| `batch` \| `dataset` \| `capture` \| `replay` \| `live` \| `reanalysis` \| null |  |
| `model_version_id` | query | string (uuid) \| null |  |
| `status` | query | `pending` \| `running` \| `completed` \| `failed` \| `cancelled` \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_InferenceRunOut_](#page_inferencerunout_)

### `GET /api/v1/inference/runs/{run_id}`

Read Run.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: [InferenceRunOut](#inferencerunout)

### `GET /api/v1/inference/runs/{run_id}/predictions`

List Predictions.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |
| `predicted` | query | string \| null | max length 100 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_PredictionSummary_](#page_predictionsummary_)

### `GET /api/v1/inference/runs/{run_id}/rows`

All results of a file run.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |
| `offset` | query | integer | min 0; default `0` |
| `limit` | query | integer | min 1; max 500; default `100` |
| `predicted` | query | string \| null | max length 100 |

Returns 200: object

### `POST /api/v1/inference/runs/{run_id}/rows/{row}`

Save one row as a prediction record.

Needed only to explain or review rows beyond the automatically stored ones.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |
| `row`* | path | integer |  |

Returns 200: [PredictionOut](#predictionout)

### `GET /api/v1/inference/runs/{run_id}/download`

Download Run.

The stored result file, or the same rows as CSV.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |
| `format` | query | `parquet` \| `csv` | default `parquet` |

Returns 200: no JSON content (empty answer or file)

### `GET /api/v1/inference/predictions/{prediction_id}`

Read Prediction.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `prediction_id`* | path | integer |  |

Returns 200: [PredictionOut](#predictionout)

### `GET /api/v1/inference/predictions/{prediction_id}/disagreement`

What comparable models predict for the same input.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `prediction_id`* | path | integer |  |

Returns 200: object

### `POST /api/v1/inference/predictions/{prediction_id}/feedback`

Add Feedback.

Records an analyst's verdict. It never changes the model or the prediction.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `prediction_id`* | path | integer |  |

Body (application/json): [FeedbackIn](#feedbackin)

Returns 201: [FeedbackOut](#feedbackout)

### `GET /api/v1/inference/predictions/{prediction_id}/feedback`

List Feedback.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `prediction_id`* | path | integer |  |

Returns 200: list of [FeedbackOut](#feedbackout)

## Explainability

### `POST /api/v1/explanations/predictions`

Explain one prediction.

Repeated requests return the stored explanation.

Body (application/json): [LocalExplanationIn](#localexplanationin)

Returns 201: [ExplanationOut](#explanationout)

### `POST /api/v1/explanations/models`

Explain a whole model.

Body (application/json): [ModelExplanationIn](#modelexplanationin)

Returns 202: [JobOut](#jobout)

### `GET /api/v1/explanations`

List Explanations.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `model_version_id` | query | string (uuid) \| null |  |
| `prediction_id` | query | integer \| null |  |
| `method` | query | string \| null | max length 32 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ExplanationSummary_](#page_explanationsummary_)

### `GET /api/v1/explanations/{explanation_id}`

Read Explanation.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `explanation_id`* | path | string (uuid) |  |

Returns 200: [ExplanationOut](#explanationout)

## Anomaly detection

### `POST /api/v1/anomalies/detectors`

Fit a detector on benign traffic.

Body (application/json): [AnomalyConfig](#anomalyconfig)

Returns 202: [TrainingRunOut](#trainingrunout)

### `GET /api/v1/anomalies`

Anomaly results.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `flagged` | query | boolean \| null | default `True` |
| `run_id` | query | string (uuid) \| null |  |
| `detector_id` | query | string (uuid) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_AnomalySummary_](#page_anomalysummary_)

### `GET /api/v1/anomalies/{result_id}`

Read Anomaly.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `result_id`* | path | integer |  |

Returns 200: [AnomalyOut](#anomalyout)

### `GET /api/v1/anomalies/{result_id}/comparison`

Compare with the benign reference traffic.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `result_id`* | path | integer |  |

Returns 200: object

## Model performance

### `GET /api/v1/performance/models/{model_id}`

How a model behaves in use.

Totals cover every processed row. Accuracy appears only where real labels exist.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `model_id`* | path | string (uuid) |  |
| `days` | query | integer | min 1; max 365; default `30` |

Returns 200: object

### `GET /api/v1/performance/active`

Active model versions and when they changed.

Returns 200: object

## Packet captures

### `POST /api/v1/captures`

Upload a PCAP or PCAPNG file.

Stores the file and queues packet, protocol and flow analysis.

Body (multipart/form-data): [Body_upload_capture_api_v1_captures_post](#body_upload_capture_api_v1_captures_post)

Returns 202: [CaptureAccepted](#captureaccepted)

### `GET /api/v1/captures`

Capture history.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `status` | query | `pending` \| `processing` \| `ready` \| `failed` \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_CaptureOut_](#page_captureout_)

### `GET /api/v1/captures/feature-compatibility`

Which model features a capture can reproduce.

Returns 200: object

### `GET /api/v1/captures/{capture_id}`

Read Capture.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id`* | path | string (uuid) |  |

Returns 200: [CaptureDetail](#capturedetail)

### `DELETE /api/v1/captures/{capture_id}`

Delete a capture with its flows and replays.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id`* | path | string (uuid) |  |

Returns 204: no JSON content (empty answer or file)

### `POST /api/v1/captures/{capture_id}/analyse`

Retry a failed analysis.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id`* | path | string (uuid) |  |

Returns 202: [JobOut](#jobout)

### `GET /api/v1/captures/{capture_id}/packets`

Dissect packets.

Header fields of each layer. Payload content is not returned, only its size.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id`* | path | string (uuid) |  |
| `offset` | query | integer | min 0; max 200000; default `0` |
| `limit` | query | integer | min 1; max 100; default `25` |

Returns 200: object

## Flow inspector

### `GET /api/v1/flows`

List Flows.

Without session_id, only flows of the original capture analysis are listed, not those of replays.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `protocol` | query | string \| null | max length 16 |
| `port` | query | integer \| null | min 0; max 65535 |
| `predicted` | query | string \| null | max length 100 |
| `anomalous` | query | boolean \| null |  |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |
| `address` | query | string \| null | Source or destination IP; max length 45 |

Returns 200: [Page_FlowListItem_](#page_flowlistitem_)

### `GET /api/v1/flows/{flow_id}`

Everything known about one flow.

Sections without information are null, with the reason in `unavailable`.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `flow_id`* | path | integer |  |

Returns 200: object

## Monitoring and replay

### `GET /api/v1/monitoring/availability`

Whether live capture is possible on this computer.

Returns 200: object

### `GET /api/v1/monitoring/interfaces`

List Interfaces.

Returns 200: list of object

### `POST /api/v1/monitoring/live`

Start live monitoring.

Starts only on this explicit request. Monitor only networks you are authorised to inspect.

Body (application/json): [LiveIn](#livein)

Returns 201: [SessionOut](#sessionout)

### `POST /api/v1/monitoring/live/{session_id}/stop`

Stop Live.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `session_id`* | path | string (uuid) |  |

Returns 200: [SessionOut](#sessionout)

### `POST /api/v1/monitoring/replays`

Replay a stored capture offline.

Reads the file locally through the same pipeline as live traffic. Nothing is sent to a network.

Body (application/json): [ReplayIn](#replayin)

Returns 202: [SessionOut](#sessionout)

### `GET /api/v1/monitoring/sessions`

Monitoring and replay history.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind` | query | `live` \| `replay` \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_SessionOut_](#page_sessionout_)

### `GET /api/v1/monitoring/sessions/{session_id}`

Read Session.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `session_id`* | path | string (uuid) |  |

Returns 200: [SessionOut](#sessionout)

### `GET /api/v1/monitoring/sessions/{session_id}/provisional-flows`

Unfinished flows of the running live session.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `session_id`* | path | string (uuid) |  |
| `limit` | query | integer | min 1; max 500; default `100` |

Returns 200: object

## Detection rules

### `GET /api/v1/rules/fields`

Fields, operators and limits for rule editors.

Returns 200: object

### `POST /api/v1/rules/validate`

Check a definition without saving it.

An invalid definition is answered with status 422 and the reasons.

Body (application/json): [RuleDefinitionIn](#ruledefinitionin)

Returns 200: object

### `POST /api/v1/rules/tests`

Dry run on stored flows.

Compares up to five versions, drafts or thresholds. Creates neither detections nor alerts.

Body (application/json): [RuleTestIn](#ruletestin)

Returns 201: [DetectionRunOut](#detectionrunout)

### `GET /api/v1/rules/tests`

Earlier dry runs.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_DetectionRunSummary_](#page_detectionrunsummary_)

### `GET /api/v1/rules/tests/{run_id}`

Read Test.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: [DetectionRunOut](#detectionrunout)

### `GET /api/v1/rules`

List Rules.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind` | query | `flow` \| `window` \| null |  |
| `status` | query | `draft` \| `enabled` \| `disabled` \| `archived` \| null |  |
| `search` | query | string \| null | max length 120 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_RuleSummary_](#page_rulesummary_)

### `POST /api/v1/rules`

Create a rule as a draft.

Body (application/json): [RuleIn](#rulein)

Returns 201: [RuleOut](#ruleout)

### `GET /api/v1/rules/{rule_id}`

Read Rule.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `rule_id`* | path | string (uuid) |  |

Returns 200: [RuleOut](#ruleout)

### `PATCH /api/v1/rules/{rule_id}`

Edit a rule; content changes add a version.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `rule_id`* | path | string (uuid) |  |

Body (application/json): [RuleEdit](#ruleedit)

Returns 200: [RuleOut](#ruleout)

### `DELETE /api/v1/rules/{rule_id}`

Delete a rule that never detected anything.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `rule_id`* | path | string (uuid) |  |

Returns 204: no JSON content (empty answer or file)

### `POST /api/v1/rules/{rule_id}/status`

Enable, disable, archive or restore.

Applies to analyses and live sessions that start afterwards. "disabled" restores an archived rule.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `rule_id`* | path | string (uuid) |  |

Body (application/json): [RuleStatusIn](#rulestatusin)

Returns 200: [RuleOut](#ruleout)

### `POST /api/v1/rules/{rule_id}/versions/{version}/restore`

Make an earlier version current.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `rule_id`* | path | string (uuid) |  |
| `version`* | path | integer |  |

Returns 200: [RuleOut](#ruleout)

### `GET /api/v1/rules/{rule_id}/history`

Rule History.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `rule_id`* | path | string (uuid) |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ActivityOut_](#page_activityout_)

### `GET /api/v1/rules/{rule_id}/executions`

What the rule did in each run, including dry runs.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `rule_id`* | path | string (uuid) |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ExecutionOut_](#page_executionout_)

## Detections

### `GET /api/v1/detections/policy`

Severity policy, alert creation and grouping.

Returns 200: object

### `GET /api/v1/detections/runs`

Engine runs on captures, replays and live sessions.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `origin` | query | `capture` \| `replay` \| `live` \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_DetectionRunSummary_](#page_detectionrunsummary_)

### `POST /api/v1/detections/runs`

Apply the current rules to stored flows.

Keeps earlier detections. Known detections are updated and never raise a second alert.

Body (application/json): [DetectionRunIn](#detectionrunin)

Returns 202: [JobOut](#jobout)

### `GET /api/v1/detections/runs/{run_id}`

Read Detection Run.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: [DetectionRunOut](#detectionrunout)

### `GET /api/v1/detections`

List Detections.

Without origin or session_id, detections of replays are left out because they repeat their capture.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `source` | query | `model` \| `anomaly` \| `flow_rule` \| `window_rule` \| `statistic` \| `behaviour` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `origin` | query | `capture` \| `replay` \| `live` \| null |  |
| `detection_type` | query | string \| null | max length 120 |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `flow_id` | query | integer \| null |  |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |
| `address` | query | string \| null | Source or destination IP; max length 45 |

Returns 200: [Page_DetectionSummary_](#page_detectionsummary_)

### `GET /api/v1/detections/{detection_id}`

A detection with its detector and supporting flows.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `detection_id`* | path | integer |  |

Returns 200: [DetectionDetail](#detectiondetail)

## Alerts

### `GET /api/v1/alerts`

List Alerts.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `status` | query | `new` \| `acknowledged` \| `investigating` \| `resolved` \| `false_positive` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `source` | query | `model` \| `anomaly` \| `flow_rule` \| `window_rule` \| `statistic` \| `behaviour` \| null |  |
| `detection_type` | query | string \| null | max length 120 |
| `model_version_id` | query | string (uuid) \| null |  |
| `rule_id` | query | string (uuid) \| null |  |
| `group_id` | query | string (uuid) \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `search` | query | string \| null | max length 200 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |
| `address` | query | string \| null | Source or destination IP; max length 45 |

Returns 200: [Page_AlertOut_](#page_alertout_)

### `POST /api/v1/alerts/status`

Change several alerts together, all or none.

Body (application/json): [AlertsStatusIn](#alertsstatusin)

Returns 200: [BulkResult](#bulkresult)

### `GET /api/v1/alerts/{alert_id}`

Read Alert.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `alert_id`* | path | string (uuid) |  |

Returns 200: [AlertOut](#alertout)

### `POST /api/v1/alerts/{alert_id}/status`

Acknowledge, investigate, resolve or mark as false positive.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `alert_id`* | path | string (uuid) |  |

Body (application/json): [AlertStatusIn](#alertstatusin)

Returns 200: [AlertOut](#alertout)

### `GET /api/v1/alerts/{alert_id}/history`

Alert History.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `alert_id`* | path | string (uuid) |  |

Returns 200: list of [ActivityOut](#activityout)

### `GET /api/v1/alert-groups`

Related alerts with first and last occurrence and count.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `source` | query | `model` \| `anomaly` \| `flow_rule` \| `window_rule` \| `statistic` \| `behaviour` \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `status` | query | `new` \| `acknowledged` \| `investigating` \| `resolved` \| `false_positive` \| null | Groups with at least one alert in this state |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |
| `address` | query | string \| null | Source or destination IP; max length 45 |

Returns 200: [Page_GroupOut_](#page_groupout_)

### `GET /api/v1/alert-groups/{group_id}`

Read Group.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `group_id`* | path | string (uuid) |  |

Returns 200: [GroupDetail](#groupdetail)

### `POST /api/v1/alert-groups/{group_id}/status`

Change every alert of the group that allows it.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `group_id`* | path | string (uuid) |  |

Body (application/json): [AlertStatusIn](#alertstatusin)

Returns 200: [BulkResult](#bulkresult)

## Investigations

### `GET /api/v1/investigations`

List Investigations.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `status` | query | `open` \| `in_progress` \| `contained` \| `resolved` \| `closed` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `owner` | query | string \| null | max length 120 |
| `search` | query | string \| null | max length 200 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_CaseOut_](#page_caseout_)

### `POST /api/v1/investigations`

Create Investigation.

Linked alerts move to "investigating" unless they were already decided.

Body (application/json): [InvestigationIn](#investigationin)

Returns 201: [CaseDetail](#casedetail)

### `GET /api/v1/investigations/{case_id}`

Read Investigation.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Returns 200: [CaseDetail](#casedetail)

### `PATCH /api/v1/investigations/{case_id}`

Edit Investigation.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [CaseEdit](#caseedit)

Returns 200: [CaseDetail](#casedetail)

### `POST /api/v1/investigations/{case_id}/status`

Set Investigation Status.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [CaseStatusIn](#casestatusin)

Returns 200: [CaseDetail](#casedetail)

### `POST /api/v1/investigations/{case_id}/notes`

Add Investigation Note.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [NoteIn](#notein)

Returns 201: [NoteOut](#noteout)

### `POST /api/v1/investigations/{case_id}/findings`

Record a conclusion of the analyst.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [FindingIn](#findingin)

Returns 201: [FindingOut](#findingout)

### `POST /api/v1/investigations/{case_id}/links`

Link an alert, flow, host or investigation.

Linking the same record again returns the existing link. Only incidents can link investigations.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [LinkIn](#linkin)

Returns 201: [LinkOut](#linkout)

### `DELETE /api/v1/investigations/{case_id}/links/{link_id}`

Remove Investigation Link.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `link_id`* | path | integer |  |

Returns 204: no JSON content (empty answer or file)

### `POST /api/v1/investigations/{case_id}/evidence/files`

Attach a file as evidence.

The file is stored unchanged and read-only, with its SHA-256. It is never opened or executed.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (multipart/form-data): [Body_add_investigation_evidence_file_api_v1_investigations__case_id__evidence_files_post](#body_add_investigation_evidence_file_api_v1_investigations__case_id__evidence_files_post)

Returns 201: [EvidenceOut](#evidenceout)

### `POST /api/v1/investigations/{case_id}/evidence/references`

Use a stored record as evidence.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [EvidenceReferenceIn](#evidencereferencein)

Returns 201: [EvidenceOut](#evidenceout)

### `GET /api/v1/investigations/{case_id}/evidence/{evidence_id}/verify`

Compare the file with its recorded hash.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `evidence_id`* | path | string (uuid) |  |

Returns 200: object

### `GET /api/v1/investigations/{case_id}/evidence/{evidence_id}/download`

Download Investigation Evidence.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `evidence_id`* | path | string (uuid) |  |

Returns 200: no JSON content (empty answer or file)

### `GET /api/v1/investigations/{case_id}/history`

Read Investigation History.

Every recorded action. GET /timeline?case_id= adds the related traffic.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ActivityOut_](#page_activityout_)

### `GET /api/investigations`

List Investigations.

Return complete investigation summaries for aggregate dashboards.

Returns 200: any

### `POST /api/investigations`

Create Investigation.

Upload a CSV file and analyse its network traffic.

Body (multipart/form-data): [Body_create_investigation_api_investigations_post](#body_create_investigation_api_investigations_post)

Returns 201: any

### `GET /api/investigations/{inv_id}`

Get Investigation.

Return an investigation and its stored flow predictions.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `inv_id`* | path | integer |  |
| `offset` | query | integer | min 0; default `0` |
| `limit` | query | integer | min 1; max 1000; default `100` |
| `category` | query | string | default `` |

Returns 200: any

### `DELETE /api/investigations/{inv_id}`

Delete Investigation.

Delete an investigation and its related flow records.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `inv_id`* | path | integer |  |

Returns 200: any

### `GET /api/investigations/{inv_id}/flows/{flow_id}/explanation`

Flow Explanation.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `inv_id`* | path | integer |  |
| `flow_id`* | path | integer |  |

Returns 200: any

### `GET /api/investigations/{inv_id}/export`

Export Flows.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `inv_id`* | path | integer |  |

Returns 200: any

## Incidents

### `GET /api/v1/incidents`

List Incidents.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `status` | query | `open` \| `in_progress` \| `contained` \| `resolved` \| `closed` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `owner` | query | string \| null | max length 120 |
| `search` | query | string \| null | max length 200 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_CaseOut_](#page_caseout_)

### `POST /api/v1/incidents`

Create Incident.

Linked alerts move to "investigating" unless they were already decided.

Body (application/json): [IncidentIn](#incidentin)

Returns 201: [CaseDetail](#casedetail)

### `GET /api/v1/incidents/{case_id}`

Read Incident.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Returns 200: [CaseDetail](#casedetail)

### `PATCH /api/v1/incidents/{case_id}`

Edit Incident.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [CaseEdit](#caseedit)

Returns 200: [CaseDetail](#casedetail)

### `POST /api/v1/incidents/{case_id}/status`

Set Incident Status.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [CaseStatusIn](#casestatusin)

Returns 200: [CaseDetail](#casedetail)

### `POST /api/v1/incidents/{case_id}/notes`

Add Incident Note.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [NoteIn](#notein)

Returns 201: [NoteOut](#noteout)

### `POST /api/v1/incidents/{case_id}/findings`

Record a conclusion of the analyst.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [FindingIn](#findingin)

Returns 201: [FindingOut](#findingout)

### `POST /api/v1/incidents/{case_id}/links`

Link an alert, flow, host or investigation.

Linking the same record again returns the existing link. Only incidents can link investigations.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [LinkIn](#linkin)

Returns 201: [LinkOut](#linkout)

### `DELETE /api/v1/incidents/{case_id}/links/{link_id}`

Remove Incident Link.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `link_id`* | path | integer |  |

Returns 204: no JSON content (empty answer or file)

### `POST /api/v1/incidents/{case_id}/evidence/files`

Attach a file as evidence.

The file is stored unchanged and read-only, with its SHA-256. It is never opened or executed.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (multipart/form-data): [Body_add_incident_evidence_file_api_v1_incidents__case_id__evidence_files_post](#body_add_incident_evidence_file_api_v1_incidents__case_id__evidence_files_post)

Returns 201: [EvidenceOut](#evidenceout)

### `POST /api/v1/incidents/{case_id}/evidence/references`

Use a stored record as evidence.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |

Body (application/json): [EvidenceReferenceIn](#evidencereferencein)

Returns 201: [EvidenceOut](#evidenceout)

### `GET /api/v1/incidents/{case_id}/evidence/{evidence_id}/verify`

Compare the file with its recorded hash.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `evidence_id`* | path | string (uuid) |  |

Returns 200: object

### `GET /api/v1/incidents/{case_id}/evidence/{evidence_id}/download`

Download Incident Evidence.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `evidence_id`* | path | string (uuid) |  |

Returns 200: no JSON content (empty answer or file)

### `GET /api/v1/incidents/{case_id}/history`

Read Incident History.

Every recorded action. GET /timeline?case_id= adds the related traffic.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `case_id`* | path | string (uuid) |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ActivityOut_](#page_activityout_)

## Assets

### `GET /api/v1/hosts`

Passively observed hosts.

A host is an address within one capture or live session. The same address elsewhere is a separate entry.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `identity` | query | string \| null | Exact MAC address or host name; max length 255 |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |
| `address` | query | string \| null | Source or destination IP; max length 45 |

Returns 200: [Page_HostOut_](#page_hostout_)

### `GET /api/v1/hosts/{host_id}`

Read Host.

Only observed facts. Operating systems and services are not guessed.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `host_id`* | path | integer |  |

Returns 200: [HostDetail](#hostdetail)

### `GET /api/v1/hosts/{host_id}/flows`

Host Flows.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `host_id`* | path | integer |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_FlowListItem_](#page_flowlistitem_)

## Topology

### `GET /api/v1/topology`

Nodes and edges for Cytoscape.js.

Needs a capture or a session. Dataset rows have no addresses and therefore no topology.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `depth` | query | integer | Steps around the address; min 1; max 3; default `1` |
| `suspicious_only` | query | boolean | default `False` |
| `protocol` | query | string \| null | max length 16 |
| `max_edges` | query | integer | min 1; max 1000; default `200` |
| `address` | query | string \| null | Source or destination IP; max length 45 |

Returns 200: object

## Threat hunting

### `GET /api/v1/hunting/fields`

Entities, fields, operators and sort columns for the query builder.

Returns 200: object

### `POST /api/v1/hunting/search`

Run a structured query.

Returns the usual page with `entity` and `milliseconds`. Items look like those of the entity's list endpoint.

Body (application/json): [HuntIn](#huntin)

Returns 200: object

### `POST /api/v1/hunting/export`

Export a query as CSV.

At most 50,000 records. The header X-Export-Truncated tells whether more exist.

Body (application/json): [HuntExportIn](#huntexportin)

Returns 200: no JSON content (empty answer or file)

### `GET /api/v1/hunting/history`

Read History.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `saved_search_id` | query | string (uuid) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_SearchExecutionOut_](#page_searchexecutionout_)

### `GET /api/v1/hunting/saved-searches`

List Saved.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_SavedSearchOut_](#page_savedsearchout_)

### `POST /api/v1/hunting/saved-searches`

Create Saved.

Body (application/json): [SavedSearchIn](#savedsearchin)

Returns 201: [SavedSearchOut](#savedsearchout)

### `GET /api/v1/hunting/saved-searches/{search_id}`

Read Saved.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `search_id`* | path | string (uuid) |  |

Returns 200: [SavedSearchOut](#savedsearchout)

### `PUT /api/v1/hunting/saved-searches/{search_id}`

Replace Saved.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `search_id`* | path | string (uuid) |  |

Body (application/json): [SavedSearchIn](#savedsearchin)

Returns 200: [SavedSearchOut](#savedsearchout)

### `DELETE /api/v1/hunting/saved-searches/{search_id}`

Delete Saved.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `search_id`* | path | string (uuid) |  |

Returns 204: no JSON content (empty answer or file)

### `POST /api/v1/hunting/saved-searches/{search_id}/run`

Run a saved search.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `search_id`* | path | string (uuid) |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |

Returns 200: object

### `GET /api/v1/hunting/connections/{kind}/{record_id}`

Connected records as Cytoscape.js elements.

Follows host, flow, prediction, detection, alert, investigation and incident.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind`* | path | `host` \| `flow` \| `alert` \| `investigation` \| `incident` |  |
| `record_id`* | path | string | max length 36 |
| `limit` | query | integer | Records per kind; min 1; max 200; default `50` |

Returns 200: object

## Timeline

### `GET /api/v1/timeline`

Detections, alerts and analyst actions in one order.

`occurred_at` is the time of the traffic or of the analyst's action, `recorded_at` the time of processing.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `50` |
| `order` | query | `asc` \| `desc` | default `desc` |
| `category` | query | list of `model_detection` \| `anomaly_observation` \| `flow_rule_match` \| `window_rule_match` \| `behaviour_observation` \| `traffic_statistic` \| `alert_created` \| `alert_activity` \| `rule_activity` \| `investigation_activity` \| `incident_activity` \| `retention_activity` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `minimum_severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `case_id` | query | string (uuid) \| null | Investigation or incident |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `include_replays` | query | boolean | default `False` |
| `address` | query | string \| null | Source or destination IP; max length 45 |

Returns 200: object

## Analytics

### `GET /api/v1/analytics/overview`

Security command centre.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `origin` | query | `capture` \| `live` \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `source` | query | `model` \| `anomaly` \| `flow_rule` \| `window_rule` \| `statistic` \| `behaviour` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `detection_type` | query | string \| null | max length 120 |

Returns 200: object

### `GET /api/v1/analytics/trends`

Traffic, predictions, anomalies, detections and alerts over time.

`auto` chooses the shortest interval that gives at most 200 points. The answer names the interval.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `interval` | query | `auto` \| `minute` \| `hour` \| `day` \| `week` | default `hour` |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `origin` | query | `capture` \| `live` \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `source` | query | `model` \| `anomaly` \| `flow_rule` \| `window_rule` \| `statistic` \| `behaviour` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `detection_type` | query | string \| null | max length 120 |

Returns 200: object

### `GET /api/v1/analytics/detections`

Detection frequency, alert decisions and most affected addresses.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `origin` | query | `capture` \| `live` \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `source` | query | `model` \| `anomaly` \| `flow_rule` \| `window_rule` \| `statistic` \| `behaviour` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `detection_type` | query | string \| null | max length 120 |

Returns 200: object

### `GET /api/v1/analytics/cases`

Investigation and incident statistics.

Returns 200: object

### `GET /api/v1/analytics/models`

Model behaviour on operational traffic.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `time_from` | query | string (date-time) \| null |  |
| `time_to` | query | string (date-time) \| null |  |
| `origin` | query | `capture` \| `live` \| null |  |
| `capture_id` | query | string (uuid) \| null |  |
| `session_id` | query | string (uuid) \| null |  |
| `source` | query | `model` \| `anomaly` \| `flow_rule` \| `window_rule` \| `statistic` \| `behaviour` \| null |  |
| `severity` | query | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `detection_type` | query | string \| null | max length 120 |

Returns 200: object

### `GET /api/v1/analytics/validations`

Results of recent validation runs.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `limit` | query | integer | min 1; max 200; default `50` |

Returns 200: object

## Validation Lab

### `POST /api/v1/validation-runs`

Start a validation run.

Offline only: labelled dataset rows, a stored capture or rules on stored flows. Nothing is sent to a network.

Body (application/json): [DatasetValidation](#datasetvalidation) \| [ReplayValidation](#replayvalidation) \| [RulesValidation](#rulesvalidation)

Returns 202: [ValidationOut](#validationout)

### `GET /api/v1/validation-runs`

List Validations.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind` | query | `dataset` \| `replay` \| `rules` \| null |  |
| `status` | query | `pending` \| `running` \| `completed` \| `failed` \| `cancelled` \| null |  |
| `model_version_id` | query | string (uuid) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ValidationSummary_](#page_validationsummary_)

### `GET /api/v1/validation-runs/{run_id}`

Read Validation.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: [ValidationOut](#validationout)

### `DELETE /api/v1/validation-runs/{run_id}`

Delete Validation.

The replay that a run created stays in the monitoring history.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 204: no JSON content (empty answer or file)

### `GET /api/v1/validation-runs/{run_id}/results`

Checked records, mistakes first.

A limited number per outcome is kept. The totals in the run count every record.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |
| `candidate` | query | string \| null | max length 160 |
| `outcome` | query | `true_positive` \| `false_positive` \| `true_negative` \| `false_negative` \| `unlabelled` \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ValidationResultOut_](#page_validationresultout_)

## Historical analysis

### `POST /api/v1/historical-analyses`

Score a stored source again.

Adds a new result and compares it with an earlier one. Earlier results never change.

Body (application/json): [ReanalysisIn](#reanalysisin)

Returns 202: [ReanalysisOut](#reanalysisout)

### `GET /api/v1/historical-analyses`

List Reanalyses.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `capture_id` | query | string (uuid) \| null |  |
| `dataset_version_id` | query | string (uuid) \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ReanalysisSummary_](#page_reanalysissummary_)

### `GET /api/v1/historical-analyses/{analysis_id}`

Read Reanalysis.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `analysis_id`* | path | string (uuid) |  |

Returns 200: [ReanalysisOut](#reanalysisout)

### `GET /api/v1/historical-analyses/{analysis_id}/changes`

Records whose prediction changed.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `analysis_id`* | path | string (uuid) |  |
| `offset` | query | integer | min 0; default `0` |
| `limit` | query | integer | min 1; max 500; default `100` |

Returns 200: object

## Retention

### `GET /api/v1/retention/usage`

Measured storage use.

Returns 200: object

### `GET /api/v1/retention/policies`

Read Policies.

Every policy is disabled until you enable it, and nothing is removed automatically.

Returns 200: object

### `PUT /api/v1/retention/policies/{category}`

Set Policy.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `category`* | path | string |  |

Body (application/json): [PolicyIn](#policyin)

Returns 200: [PolicyOut](#policyout)

### `POST /api/v1/retention/preview`

What would be removed now.

Removes nothing. Returns the confirmation code that a run needs.

Body (application/json): [RetentionPreviewIn](#retentionpreviewin)

Returns 200: object

### `POST /api/v1/retention/runs`

Remove expired records.

Cannot be undone. Needs the code of a preview that still describes the same records.

Body (application/json): [RetentionRunIn](#retentionrunin)

Returns 201: [RetentionRunOut](#retentionrunout)

### `GET /api/v1/retention/runs`

List Retention Runs.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_RetentionRunOut_](#page_retentionrunout_)

### `GET /api/v1/retention/runs/{run_id}/archive`

Download the archive of a run.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `run_id`* | path | string (uuid) |  |

Returns 200: no JSON content (empty answer or file)

## Reports

### `GET /api/v1/reports/types`

Available reports and what they need.

Returns 200: list of object

### `POST /api/v1/reports`

Create a PDF or CSV report.

A report is a snapshot of stored records and is never changed afterwards.

Body (application/json): [ReportIn](#reportin)

Returns 201: [ReportOut](#reportout)

### `GET /api/v1/reports`

List Reports.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `kind` | query | string \| null | max length 32 |
| `format` | query | `pdf` \| `csv` \| null |  |
| `page` | query | integer | min 1; max 1000000; default `1` |
| `page_size` | query | integer | min 1; max 200; default `25` |
| `sort` | query | string \| null | Column to sort by; max length 50 |
| `order` | query | `asc` \| `desc` | default `desc` |

Returns 200: [Page_ReportOut_](#page_reportout_)

### `GET /api/v1/reports/{report_id}`

Read Report.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `report_id`* | path | string (uuid) |  |

Returns 200: [ReportOut](#reportout)

### `DELETE /api/v1/reports/{report_id}`

Delete Report.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `report_id`* | path | string (uuid) |  |

Returns 204: no JSON content (empty answer or file)

### `GET /api/v1/reports/{report_id}/download`

Download Report.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `report_id`* | path | string (uuid) |  |

Returns 200: no JSON content (empty answer or file)

### `GET /api/reports/{inv_id}/pdf`

Download Investigation Report.

Generate and download an investigation PDF report.

| Parameter | In | Type | Notes |
| --- | --- | --- | --- |
| `inv_id`* | path | integer |  |

Returns 200: any

## Predictions

### `POST /api/prediction`

Predict Single.

Predict one network traffic record.

Body (application/json): object

Returns 200: any

### `POST /api/prediction/batch`

Predict Batch.

Predict multiple network traffic records.

Body (application/json): object

Returns 200: any

### `GET /api/prediction/model-info`

Model Information.

Return information about the loaded Random Forest model.

Returns 200: any

### `POST /api/prediction/explain`

Explain Prediction.

Body (application/json): object

Returns 200: any

### `GET /api/prediction/evaluation`

Saved Evaluation.

Returns 200: any

## System

### `GET /`

API and legacy model status.

Returns 200: any

### `GET /health`

Readiness of the API, database and legacy model.

Returns 200: any

## WebSocket

### `/api/v1/monitoring/sessions/{session_id}/updates?after=<flow id>`

Pushes `{type: "update", session, completed_flows, more_flows_waiting}` about once a second until the session ends. `after` resumes after a flow id.
Close codes: 1008 for an origin that is not allowed, 4404 for an unknown session.

## Schemas

### ActivityOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `category`* | string |  |
| `action`* | string |  |
| `title`* | string |  |
| `severity`* | string \| null |  |
| `details`* | object |  |
| `alert_id`* | string (uuid) \| null |  |
| `case_id`* | string (uuid) \| null |  |
| `rule_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |

### AlertOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `group_id`* | string (uuid) |  |
| `title`* | string |  |
| `description`* | string |  |
| `severity`* | string |  |
| `status`* | string |  |
| `occurred_at`* | string (date-time) |  |
| `resolution_note`* | string \| null |  |
| `created_at`* | string (date-time) |  |
| `updated_at`* | string (date-time) |  |
| `detection`* | [DetectionOut](#detectionout) |  |

### AlertStatusIn

| Field | Type | Notes |
| --- | --- | --- |
| `status`* | `acknowledged` \| `investigating` \| `resolved` \| `false_positive` |  |
| `note` | string \| null | Required for resolved and false_positive; max length 2000 |

### AlertsStatusIn

| Field | Type | Notes |
| --- | --- | --- |
| `status`* | `acknowledged` \| `investigating` \| `resolved` \| `false_positive` |  |
| `note` | string \| null | Required for resolved and false_positive; max length 2000 |
| `alert_ids`* | list of string (uuid) | min items 1; max items 1000 |

### All

| Field | Type | Notes |
| --- | --- | --- |
| `all`* | list of [Leaf](#leaf) \| [All](#all) \| [AnyOf](#anyof) \| [Not](#not) | min items 1; max items 50 |

### AnomalyConfig

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string \| null | max length 100 |
| `algorithm`* | `isolation_forest` \| `local_outlier_factor` \| `one_class_svm` |  |
| `split_id`* | string (uuid) |  |
| `feature_set` | `full` \| `capture` | default `full` |
| `reference_rows` | integer \| null | Benign training rows used as reference; min 100.0 |
| `target_false_positive_rate` | number | Share of benign validation rows above the threshold; above 0.0; max 0.2; default `0.01` |
| `n_estimators` | integer | Isolation Forest only; min 10.0; max 500.0; default `200` |
| `max_samples` | integer | Isolation Forest only: rows per tree; min 16.0; max 8192.0; default `1024` |
| `n_neighbors` | integer | Local Outlier Factor only; min 2.0; max 200.0; default `20` |
| `nu` | number | One-Class SVM only; above 0.0; max 0.5; default `0.01` |
| `seed` | integer | min 0.0; default `42` |

### AnomalyOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `detector_id`* | string (uuid) |  |
| `run_id`* | string (uuid) |  |
| `row`* | integer |  |
| `prediction_id`* | integer \| null |  |
| `flow_id`* | integer \| null |  |
| `score`* | number |  |
| `threshold`* | number |  |
| `is_anomaly`* | boolean |  |
| `observations`* | list of object |  |
| `created_at`* | string (date-time) |  |
| `features`* | object of number \| null |  |

### AnomalySummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `detector_id`* | string (uuid) |  |
| `run_id`* | string (uuid) |  |
| `row`* | integer |  |
| `prediction_id`* | integer \| null |  |
| `flow_id`* | integer \| null |  |
| `score`* | number |  |
| `threshold`* | number |  |
| `is_anomaly`* | boolean |  |
| `observations`* | list of object |  |
| `created_at`* | string (date-time) |  |

### AnyOf

| Field | Type | Notes |
| --- | --- | --- |
| `any`* | list of [Leaf](#leaf) \| [All](#all) \| [AnyOf](#anyof) \| [Not](#not) | min items 1; max items 50 |

### BatchIn

| Field | Type | Notes |
| --- | --- | --- |
| `records`* | list of object of number \| null | min items 1; max items 1000 |
| `model_version_id` | string (uuid) \| null |  |
| `anomaly` | boolean | default `False` |

### Body_add_incident_evidence_file_api_v1_incidents__case_id__evidence_files_post

| Field | Type | Notes |
| --- | --- | --- |
| `file`* | string |  |
| `title` | string \| null | max length 200 |
| `description` | string | max length 20000; default `` |

### Body_add_investigation_evidence_file_api_v1_investigations__case_id__evidence_files_post

| Field | Type | Notes |
| --- | --- | --- |
| `file`* | string |  |
| `title` | string \| null | max length 200 |
| `description` | string | max length 20000; default `` |

### Body_create_investigation_api_investigations_post

| Field | Type | Notes |
| --- | --- | --- |
| `file`* | string |  |

### Body_upload_capture_api_v1_captures_post

| Field | Type | Notes |
| --- | --- | --- |
| `file`* | string | PCAP or PCAPNG |
| `name` | string \| null | max length 200 |

### Body_upload_dataset_api_v1_datasets_uploads_post

| Field | Type | Notes |
| --- | --- | --- |
| `file`* | string | CSV (UTF-8) or Parquet |
| `name` | string \| null | max length 200 |
| `description` | string \| null | max length 2000 |

### Body_upload_version_api_v1_datasets__dataset_id__versions_post

| Field | Type | Notes |
| --- | --- | --- |
| `file`* | string |  |

### BulkResult

| Field | Type | Notes |
| --- | --- | --- |
| `updated`* | integer |  |
| `status`* | string |  |

### Candidate

| Field | Type | Notes |
| --- | --- | --- |
| `rule_id` | string (uuid) \| null |  |
| `version` | integer \| null | Null means the current version; min 1.0 |
| `definition` | object \| null | An unsaved draft, instead of rule_id |
| `name` | string \| null | max length 100 |
| `thresholds` | list of number \| null | Values to try for the first window condition; min items 1; max items 10 |

### CaptureAccepted

| Field | Type | Notes |
| --- | --- | --- |
| `capture`* | [CaptureOut](#captureout) |  |
| `job`* | [JobOut](#jobout) |  |

### CaptureDetail

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `status`* | string |  |
| `status_message`* | string \| null |  |
| `packet_count`* | integer \| null |  |
| `flow_count`* | integer \| null |  |
| `first_packet_at`* | string (date-time) \| null |  |
| `last_packet_at`* | string (date-time) \| null |  |
| `file`* | [FileOut](#fileout) |  |
| `created_at`* | string (date-time) |  |
| `details`* | object |  |

### CaptureOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `status`* | string |  |
| `status_message`* | string \| null |  |
| `packet_count`* | integer \| null |  |
| `flow_count`* | integer \| null |  |
| `first_packet_at`* | string (date-time) \| null |  |
| `last_packet_at`* | string (date-time) \| null |  |
| `file`* | [FileOut](#fileout) |  |
| `created_at`* | string (date-time) |  |

### CaseDetail

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `reference`* | string |  |
| `kind`* | string |  |
| `title`* | string |  |
| `description`* | string |  |
| `severity`* | string |  |
| `status`* | string |  |
| `owner`* | string \| null |  |
| `resolution`* | string \| null |  |
| `created_at`* | string (date-time) |  |
| `updated_at`* | string (date-time) |  |
| `resolved_at`* | string (date-time) \| null |  |
| `allowed_statuses`* | list of string |  |
| `notes`* | list of [NoteOut](#noteout) |  |
| `findings`* | list of [FindingOut](#findingout) |  |
| `links`* | list of [LinkOut](#linkout) |  |
| `evidence`* | list of [EvidenceOut](#evidenceout) |  |
| `incidents`* | list of [CaseOut](#caseout) | Incidents that link this investigation |

### CaseEdit

| Field | Type | Notes |
| --- | --- | --- |
| `title` | string \| null | max length 200 |
| `description` | string \| null | max length 20000 |
| `severity` | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `owner` | string \| null | max length 120 |

### CaseOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `reference`* | string |  |
| `kind`* | string |  |
| `title`* | string |  |
| `description`* | string |  |
| `severity`* | string |  |
| `status`* | string |  |
| `owner`* | string \| null |  |
| `resolution`* | string \| null |  |
| `created_at`* | string (date-time) |  |
| `updated_at`* | string (date-time) |  |
| `resolved_at`* | string (date-time) \| null |  |

### CaseStatusIn

| Field | Type | Notes |
| --- | --- | --- |
| `status`* | `open` \| `in_progress` \| `contained` \| `resolved` \| `closed` |  |
| `resolution` | string \| null | Required for resolved; max length 20000 |

### CompatibilityOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `dataset_version_id`* | string (uuid) |  |
| `feature_schema_id`* | string (uuid) |  |
| `compatible`* | boolean |  |
| `report`* | object |  |
| `created_at`* | string (date-time) |  |

### CompatibilityRequest

| Field | Type | Notes |
| --- | --- | --- |
| `feature_schema_id`* | string (uuid) |  |

### ConfigIn

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 100 |
| `config`* | [PreprocessingConfig](#preprocessingconfig) |  |

### ConfigOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `version`* | integer |  |
| `content_hash`* | string |  |
| `config`* | object |  |
| `created_at`* | string (date-time) |  |

### DatasetAccepted

| Field | Type | Notes |
| --- | --- | --- |
| `dataset`* | [DatasetOut](#datasetout) |  |
| `job`* | [JobOut](#jobout) |  |

### DatasetOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `kind`* | string |  |
| `description`* | string \| null |  |
| `provenance`* | object |  |
| `archived_at`* | string (date-time) \| null |  |
| `created_at`* | string (date-time) |  |
| `updated_at`* | string (date-time) |  |
| `current`* | [VersionOut](#versionout) |  |

### DatasetRegister

| Field | Type | Notes |
| --- | --- | --- |
| `relative_path`* | string | Path inside the datasets folder; max length 400 |
| `name`* | string | max length 200 |

### DatasetRunIn

| Field | Type | Notes |
| --- | --- | --- |
| `dataset_id`* | string (uuid) |  |
| `version` | integer \| null | min 1.0 |
| `model_version_id` | string (uuid) \| null |  |
| `anomaly` | boolean | default `False` |
| `label_column` | string \| null | Found automatically when it has the dataset's name; max length 200 |

### DatasetValidation

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 200 |
| `kind`* | `dataset` |  |
| `model_version_id`* | string (uuid) |  |
| `selection` | [RowSelection](#rowselection) | default `{'subset': 'validation', 'include_benign': True, 'rows_per_label': 500, 'seed': 7}` |

### DeploymentOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `slot`* | string |  |
| `action`* | string |  |
| `activated_at`* | string (date-time) |  |
| `deactivated_at`* | string (date-time) \| null |  |
| `model`* | [ModelSummary](#modelsummary) |  |

### DetectionDetail

| Field | Type | Notes |
| --- | --- | --- |
| `detection`* | [DetectionOut](#detectionout) |  |
| `model`* | [ModelSummary](#modelsummary) \| null |  |
| `rule`* | [RuleReference](#rulereference) \| null |  |
| `flows`* | list of [FlowSummary](#flowsummary) | The flow, or up to 200 supporting flows |
| `alert_id`* | string (uuid) \| null |  |

### DetectionOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `source`* | string |  |
| `detection_type`* | string |  |
| `title`* | string |  |
| `severity`* | string |  |
| `severity_basis`* | string |  |
| `confidence`* | number \| null | Classifier confidence; null for every other source |
| `score`* | number \| null | Anomaly score or first measured rule value; not a probability |
| `threshold`* | number \| null |  |
| `model_version_id`* | string (uuid) \| null |  |
| `rule_version_id`* | string (uuid) \| null |  |
| `builtin`* | string \| null |  |
| `origin`* | string |  |
| `run_id`* | string (uuid) |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `flow_id`* | integer \| null |  |
| `prediction_id`* | integer \| null |  |
| `anomaly_id`* | integer \| null |  |
| `src_ip`* | string \| null |  |
| `dst_ip`* | string \| null |  |
| `dst_port`* | integer \| null |  |
| `protocol`* | string \| null |  |
| `occurred_at`* | string (date-time) | Time of the traffic |
| `ended_at`* | string (date-time) |  |
| `created_at`* | string (date-time) | Time of processing |
| `evidence`* | object |  |

### DetectionRunIn

| Field | Type | Notes |
| --- | --- | --- |
| `capture_id` | string (uuid) \| null |  |
| `session_id` | string (uuid) \| null |  |

### DetectionRunOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `origin`* | string |  |
| `status`* | string |  |
| `creates_alerts`* | boolean |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `inference_run_id`* | string (uuid) \| null |  |
| `summary`* | object |  |
| `error_message`* | string \| null |  |
| `created_at`* | string (date-time) |  |
| `completed_at`* | string (date-time) \| null |  |
| `configuration`* | object |  |
| `executions`* | list of [ExecutionOut](#executionout) |  |

### DetectionRunSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `origin`* | string |  |
| `status`* | string |  |
| `creates_alerts`* | boolean |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `inference_run_id`* | string (uuid) \| null |  |
| `summary`* | object |  |
| `error_message`* | string \| null |  |
| `created_at`* | string (date-time) |  |
| `completed_at`* | string (date-time) \| null |  |

### DetectionSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `source`* | string |  |
| `detection_type`* | string |  |
| `title`* | string |  |
| `severity`* | string |  |
| `severity_basis`* | string |  |
| `confidence`* | number \| null | Classifier confidence; null for every other source |
| `score`* | number \| null | Anomaly score or first measured rule value; not a probability |
| `threshold`* | number \| null |  |
| `model_version_id`* | string (uuid) \| null |  |
| `rule_version_id`* | string (uuid) \| null |  |
| `builtin`* | string \| null |  |
| `origin`* | string |  |
| `run_id`* | string (uuid) |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `flow_id`* | integer \| null |  |
| `prediction_id`* | integer \| null |  |
| `anomaly_id`* | integer \| null |  |
| `src_ip`* | string \| null |  |
| `dst_ip`* | string \| null |  |
| `dst_port`* | integer \| null |  |
| `protocol`* | string \| null |  |
| `occurred_at`* | string (date-time) | Time of the traffic |
| `ended_at`* | string (date-time) |  |
| `created_at`* | string (date-time) | Time of processing |

### EnsembleConfig

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 100 |
| `method`* | `soft_voting` \| `weighted_voting` \| `stacking` |  |
| `member_ids`* | list of string (uuid) | min items 2; max items 4 |
| `folds` | integer | Used by stacking for out-of-fold predictions; min 2.0; max 5.0; default `3` |
| `seed` | integer | min 0.0; default `42` |

### EvaluationOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `subset`* | string |  |
| `independence`* | string |  |
| `dataset_version_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |
| `model_version_id`* | string (uuid) |  |
| `metrics`* | object |  |

### EvaluationSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `subset`* | string |  |
| `independence`* | string |  |
| `dataset_version_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |

### EvidenceOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `kind`* | string |  |
| `title`* | string |  |
| `description`* | string |  |
| `reference_id`* | string (uuid) \| null |  |
| `sha256`* | string \| null |  |
| `file`* | [FileOut](#fileout) \| null |  |
| `created_at`* | string (date-time) |  |

### EvidenceReferenceIn

| Field | Type | Notes |
| --- | --- | --- |
| `kind`* | `capture` \| `dataset` \| `validation` \| `reanalysis` \| `report` \| `explanation` |  |
| `id`* | string (uuid) | For datasets: the dataset version |
| `title` | string \| null | max length 200 |
| `description` | string | max length 20000; default `` |

### ExecutionOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `run_id`* | string (uuid) |  |
| `rule_version_id`* | string (uuid) \| null |  |
| `flows_evaluated`* | integer |  |
| `matches`* | integer |  |
| `undetermined`* | integer | Flows for which a needed field was unavailable |
| `seconds`* | number |  |
| `result`* | object |  |
| `created_at`* | string (date-time) |  |

### ExplanationOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `method`* | string |  |
| `model_version_id`* | string (uuid) |  |
| `feature_schema_id`* | string (uuid) |  |
| `prediction_id`* | integer \| null |  |
| `parameters`* | object |  |
| `seconds`* | number |  |
| `created_at`* | string (date-time) |  |
| `result`* | object |  |

### ExplanationSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `method`* | string |  |
| `model_version_id`* | string (uuid) |  |
| `feature_schema_id`* | string (uuid) |  |
| `prediction_id`* | integer \| null |  |
| `parameters`* | object |  |
| `seconds`* | number |  |
| `created_at`* | string (date-time) |  |

### FeatureSchemaIn

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 100 |
| `description` | string \| null | max length 1000 |
| `columns`* | list of [SchemaColumnIn](#schemacolumnin) | min items 1; max items 1000 |

### FeatureSchemaOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `version`* | integer |  |
| `description`* | string \| null |  |
| `content_hash`* | string |  |
| `created_at`* | string (date-time) |  |
| `preprocessing_requirements`* | object |  |
| `columns`* | list of [SchemaColumnOut](#schemacolumnout) |  |

### FeatureSchemaSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `version`* | integer |  |
| `description`* | string \| null |  |
| `content_hash`* | string |  |
| `created_at`* | string (date-time) |  |

### FeedbackIn

| Field | Type | Notes |
| --- | --- | --- |
| `verdict`* | `false_positive` \| `true_positive` \| `false_negative` \| `true_negative` \| `unsure` |  |
| `note` | string \| null | max length 2000 |

### FeedbackOut

| Field | Type | Notes |
| --- | --- | --- |
| `verdict`* | `false_positive` \| `true_positive` \| `false_negative` \| `true_negative` \| `unsure` |  |
| `note` | string \| null | max length 2000 |
| `id`* | integer |  |
| `prediction_id`* | integer |  |
| `created_at`* | string (date-time) |  |

### FileOut

| Field | Type | Notes |
| --- | --- | --- |
| `original_filename`* | string |  |
| `format`* | string |  |
| `size_bytes`* | integer |  |
| `sha256`* | string |  |
| `area`* | string |  |
| `relative_path`* | string |  |

### FindingIn

| Field | Type | Notes |
| --- | --- | --- |
| `title`* | string | max length 200 |
| `description` | string | max length 20000; default `` |
| `severity`* | `info` \| `low` \| `medium` \| `high` \| `critical` |  |
| `verdict`* | `confirmed_malicious` \| `suspicious` \| `benign` \| `inconclusive` |  |

### FindingOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `title`* | string |  |
| `description`* | string |  |
| `severity`* | string |  |
| `verdict`* | string |  |
| `created_at`* | string (date-time) |  |

### FlowListItem

A flow with the outcome of its original analysis. Null means that the flow was not scored.

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `src_ip`* | string |  |
| `dst_ip`* | string |  |
| `src_port`* | integer \| null |  |
| `dst_port`* | integer \| null |  |
| `protocol`* | string |  |
| `started_at`* | string (date-time) |  |
| `ended_at`* | string (date-time) |  |
| `duration_us`* | integer |  |
| `fwd_packets`* | integer |  |
| `bwd_packets`* | integer |  |
| `fwd_bytes`* | integer |  |
| `bwd_bytes`* | integer |  |
| `wire_bytes`* | integer |  |
| `termination`* | string |  |
| `complete`* | boolean |  |
| `not_scored_reason`* | string \| null |  |
| `predicted` | string \| null |  |
| `confidence` | number \| null |  |
| `is_anomaly` | boolean \| null |  |

### FlowSelection

| Field | Type | Notes |
| --- | --- | --- |
| `capture_ids` | list of string (uuid) | max items 50; default `[]` |
| `session_ids` | list of string (uuid) | max items 50; default `[]` |
| `time_from` | string (date-time) \| null |  |
| `time_to` | string (date-time) \| null |  |

### FlowSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `src_ip`* | string |  |
| `dst_ip`* | string |  |
| `src_port`* | integer \| null |  |
| `dst_port`* | integer \| null |  |
| `protocol`* | string |  |
| `started_at`* | string (date-time) |  |
| `ended_at`* | string (date-time) |  |
| `duration_us`* | integer |  |
| `fwd_packets`* | integer |  |
| `bwd_packets`* | integer |  |
| `fwd_bytes`* | integer |  |
| `bwd_bytes`* | integer |  |
| `wire_bytes`* | integer |  |
| `termination`* | string |  |
| `complete`* | boolean |  |
| `not_scored_reason`* | string \| null |  |

### GroupDetail

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `title`* | string |  |
| `source`* | string |  |
| `detection_type`* | string |  |
| `severity`* | string |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `src_ip`* | string \| null |  |
| `dst_ip`* | string \| null |  |
| `first_occurrence`* | string (date-time) |  |
| `last_occurrence`* | string (date-time) |  |
| `alert_count`* | integer |  |
| `created_at`* | string (date-time) |  |
| `alerts_by_status`* | object of integer |  |
| `related_groups`* | list of [GroupOut](#groupout) | Same context and a shared address, close in time. Shown, never merged. |

### GroupOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `title`* | string |  |
| `source`* | string |  |
| `detection_type`* | string |  |
| `severity`* | string |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `src_ip`* | string \| null |  |
| `dst_ip`* | string \| null |  |
| `first_occurrence`* | string (date-time) |  |
| `last_occurrence`* | string (date-time) |  |
| `alert_count`* | integer |  |
| `created_at`* | string (date-time) |  |

### HTTPValidationError

| Field | Type | Notes |
| --- | --- | --- |
| `detail` | list of [ValidationError](#validationerror) |  |

### HostDetail

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `ip`* | string |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `first_seen`* | string (date-time) |  |
| `last_seen`* | string (date-time) |  |
| `flows_as_source`* | integer |  |
| `flows_as_destination`* | integer |  |
| `wire_bytes`* | integer |  |
| `protocols`* | object of integer |  |
| `observations`* | list of [ObservationOut](#observationout) |  |
| `related`* | object |  |

### HostOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `ip`* | string |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `first_seen`* | string (date-time) |  |
| `last_seen`* | string (date-time) |  |
| `flows_as_source`* | integer |  |
| `flows_as_destination`* | integer |  |
| `wire_bytes`* | integer |  |
| `protocols`* | object of integer |  |
| `observations`* | list of [ObservationOut](#observationout) |  |

### HuntExportIn

| Field | Type | Notes |
| --- | --- | --- |
| `query`* | [HuntQuery](#huntquery) |  |

### HuntIn

| Field | Type | Notes |
| --- | --- | --- |
| `query`* | [HuntQuery](#huntquery) |  |
| `page` | integer | min 1.0; max 1000000.0; default `1` |
| `page_size` | integer | min 1.0; max 200.0; default `25` |

### HuntQuery

| Field | Type | Notes |
| --- | --- | --- |
| `entity`* | `flows` \| `detections` \| `alerts` \| `hosts` |  |
| `where` | [Leaf](#leaf) \| [All](#all) \| [AnyOf](#anyof) \| [Not](#not) \| null |  |
| `include_replays` | boolean | Replays repeat traffic of their capture; default `False` |
| `sort` | string \| null | max length 50 |
| `order` | `asc` \| `desc` | default `desc` |

### IncidentIn

| Field | Type | Notes |
| --- | --- | --- |
| `title`* | string | max length 200 |
| `description` | string | max length 20000; default `` |
| `severity` | `info` \| `low` \| `medium` \| `high` \| `critical` | default `medium` |
| `owner` | string \| null | Free text; there are no user accounts; max length 120 |
| `alert_ids` | list of string (uuid) | max items 200; default `[]` |
| `investigation_ids` | list of string (uuid) | max items 50; default `[]` |

### InferenceRunOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `source`* | string |  |
| `status`* | string |  |
| `error_message`* | string \| null |  |
| `model_version_id`* | string (uuid) |  |
| `anomaly_model_id`* | string (uuid) \| null |  |
| `job_id`* | string (uuid) \| null |  |
| `dataset_version_id`* | string (uuid) \| null |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `row_count`* | integer |  |
| `stored_rows`* | integer | Rows saved as prediction records; file runs keep every row in their output file |
| `summary`* | object |  |
| `created_at`* | string (date-time) |  |
| `completed_at`* | string (date-time) \| null |  |

### InvestigationIn

| Field | Type | Notes |
| --- | --- | --- |
| `title`* | string | max length 200 |
| `description` | string | max length 20000; default `` |
| `severity` | `info` \| `low` \| `medium` \| `high` \| `critical` | default `medium` |
| `owner` | string \| null | Free text; there are no user accounts; max length 120 |
| `alert_ids` | list of string (uuid) | max items 200; default `[]` |

### JobOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `type`* | string |  |
| `status`* | string |  |
| `dataset_id`* | string (uuid) \| null |  |
| `payload`* | object |  |
| `result`* | object \| null |  |
| `progress_current`* | integer \| null |  |
| `progress_total`* | integer \| null |  |
| `progress_percent`* | number \| null | Null when progress cannot be measured |
| `progress_message`* | string \| null |  |
| `error_code`* | string \| null |  |
| `error_message`* | string \| null |  |
| `cancel_requested`* | boolean |  |
| `attempts`* | integer |  |
| `created_at`* | string (date-time) |  |
| `started_at`* | string (date-time) \| null |  |
| `heartbeat_at`* | string (date-time) \| null |  |
| `completed_at`* | string (date-time) \| null |  |

### LabelRule

Ground truth that the analyst knows for a capture, for example from a lab protocol.

| Field | Type | Notes |
| --- | --- | --- |
| `match`* | [Leaf](#leaf) \| [All](#all) \| [AnyOf](#anyof) \| [Not](#not) |  |
| `label`* | string | 'Benign' or an attack name; max length 100 |

### Leaf

| Field | Type | Notes |
| --- | --- | --- |
| `field`* | string | max length 100 |
| `op`* | `eq` \| `ne` \| `gt` \| `gte` \| `lt` \| `lte` \| `between` \| `in` \| `not_in` \| `contains` \| `in_subnet` \| `not_in_subnet` \| `is_missing` \| `is_present` |  |
| `value` | any |  |

### LinkIn

| Field | Type | Notes |
| --- | --- | --- |
| `kind`* | `alert` \| `flow` \| `host` \| `investigation` |  |
| `id`* | string (uuid) \| integer | A number for flows and hosts, otherwise a UUID |

### LinkOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `kind`* | string |  |
| `alert_id`* | string (uuid) \| null |  |
| `flow_id`* | integer \| null |  |
| `host_id`* | integer \| null |  |
| `investigation_id`* | string (uuid) \| null |  |
| `snapshot`* | object | Facts kept from the time of linking; they survive deletion of the record |
| `created_at`* | string (date-time) |  |

### LiveIn

| Field | Type | Notes |
| --- | --- | --- |
| `interface`* | string | max length 200 |
| `authorised`* | `True` | Confirms that you may inspect this network |
| `idle_timeout_seconds` | integer | Flows closed earlier than 120 s are not scored; min 10.0; max 120.0; default `120` |
| `max_seconds` | integer | min 5.0; max 86400.0; default `3600` |

### LocalExplanationIn

| Field | Type | Notes |
| --- | --- | --- |
| `prediction_id`* | integer | min 1.0 |
| `method` | `shap` \| `lime` | default `shap` |
| `top` | integer | Contributions per class; min 1.0; max 60.0; default `15` |

### LogOut

| Field | Type | Notes |
| --- | --- | --- |
| `job_id`* | string (uuid) |  |
| `size_bytes`* | integer |  |
| `truncated`* | boolean | True when only the end of the log is returned |
| `text`* | string |  |

### ModelExplanationIn

| Field | Type | Notes |
| --- | --- | --- |
| `model_version_id`* | string (uuid) |  |
| `method`* | `shap_global` \| `permutation` \| `interactions` \| `disagreement` |  |

### ModelOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `version`* | integer |  |
| `kind`* | string |  |
| `algorithm`* | string |  |
| `target`* | string |  |
| `feature_set`* | string |  |
| `split_id`* | string (uuid) |  |
| `deployment_status`* | string | candidate, registered, active or retired |
| `active_slots`* | list of string |  |
| `trained_at`* | string (date-time) |  |
| `registered_at`* | string (date-time) \| null |  |
| `run_id`* | string (uuid) \| null |  |
| `dataset_version_id`* | string (uuid) |  |
| `feature_schema_id`* | string (uuid) |  |
| `classes`* | list of string |  |
| `label_mapping`* | object of string |  |
| `preprocessing`* | object |  |
| `hyperparameters`* | object |  |
| `training_config`* | object |  |
| `details`* | object |  |
| `artifact`* | [FileOut](#fileout) |  |
| `evaluations`* | list of [EvaluationSummary](#evaluationsummary) |  |

### ModelSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `version`* | integer |  |
| `kind`* | string |  |
| `algorithm`* | string |  |
| `target`* | string |  |
| `feature_set`* | string |  |
| `split_id`* | string (uuid) |  |
| `deployment_status`* | string | candidate, registered, active or retired |
| `active_slots`* | list of string |  |
| `trained_at`* | string (date-time) |  |
| `registered_at`* | string (date-time) \| null |  |

### Not

| Field | Type | Notes |
| --- | --- | --- |
| `not`* | [Leaf](#leaf) \| [All](#all) \| [AnyOf](#anyof) \| [Not](#not) |  |

### NoteIn

| Field | Type | Notes |
| --- | --- | --- |
| `text`* | string | max length 20000 |

### NoteOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `text`* | string |  |
| `created_at`* | string (date-time) |  |

### ObservationOut

| Field | Type | Notes |
| --- | --- | --- |
| `kind`* | string |  |
| `value`* | string |  |
| `source`* | string |  |
| `first_seen`* | string (date-time) |  |
| `last_seen`* | string (date-time) |  |
| `count`* | integer |  |

### Page_ActivityOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ActivityOut](#activityout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_AlertOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [AlertOut](#alertout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_AnomalySummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [AnomalySummary](#anomalysummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_CaptureOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [CaptureOut](#captureout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_CaseOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [CaseOut](#caseout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ConfigOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ConfigOut](#configout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_DatasetOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [DatasetOut](#datasetout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_DetectionRunSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [DetectionRunSummary](#detectionrunsummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_DetectionSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [DetectionSummary](#detectionsummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ExecutionOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ExecutionOut](#executionout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ExplanationSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ExplanationSummary](#explanationsummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_FeatureSchemaSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [FeatureSchemaSummary](#featureschemasummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_FlowListItem_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [FlowListItem](#flowlistitem) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_GroupOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [GroupOut](#groupout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_HostOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [HostOut](#hostout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_InferenceRunOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [InferenceRunOut](#inferencerunout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_JobOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [JobOut](#jobout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ModelSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ModelSummary](#modelsummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_PredictionSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [PredictionSummary](#predictionsummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ReanalysisSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ReanalysisSummary](#reanalysissummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ReportOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ReportOut](#reportout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_RetentionRunOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [RetentionRunOut](#retentionrunout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_RuleSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [RuleSummary](#rulesummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_SavedSearchOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [SavedSearchOut](#savedsearchout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_SearchExecutionOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [SearchExecutionOut](#searchexecutionout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_SessionOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [SessionOut](#sessionout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_TrainingRunSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [TrainingRunSummary](#trainingrunsummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ValidationResultOut_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ValidationResultOut](#validationresultout) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### Page_ValidationSummary_

| Field | Type | Notes |
| --- | --- | --- |
| `items`* | list of [ValidationSummary](#validationsummary) |  |
| `total`* | integer |  |
| `page`* | integer |  |
| `page_size`* | integer |  |
| `pages`* | integer |  |

### PolicyIn

| Field | Type | Notes |
| --- | --- | --- |
| `enabled`* | boolean |  |
| `keep_days`* | integer | min 1.0; max 3650.0 |
| `action` | `delete` \| `archive` | default `archive` |

### PolicyOut

| Field | Type | Notes |
| --- | --- | --- |
| `category`* | string |  |
| `enabled`* | boolean |  |
| `keep_days`* | integer |  |
| `action`* | string |  |
| `updated_at`* | string (date-time) |  |

### PredictionOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `run_id`* | string (uuid) |  |
| `model_version_id`* | string (uuid) |  |
| `row`* | integer |  |
| `flow_id`* | integer \| null |  |
| `predicted`* | string |  |
| `confidence`* | number |  |
| `created_at`* | string (date-time) |  |
| `probabilities`* | object of number |  |
| `features`* | object of number \| null |  |
| `imputed_features`* | list of string |  |

### PredictionSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `run_id`* | string (uuid) |  |
| `model_version_id`* | string (uuid) |  |
| `row`* | integer |  |
| `flow_id`* | integer \| null |  |
| `predicted`* | string |  |
| `confidence`* | number |  |
| `created_at`* | string (date-time) |  |

### PredictionsOut

| Field | Type | Notes |
| --- | --- | --- |
| `run`* | [InferenceRunOut](#inferencerunout) |  |
| `predictions`* | list of [PredictionOut](#predictionout) |  |

### PreprocessingConfig

Everything needed to reproduce a split and its transformation.

| Field | Type | Notes |
| --- | --- | --- |
| `label_column` | string | default `Label` |
| `class_column` | string \| null |  |
| `label_map` | object of string | Detailed label -> broad class |
| `benign_label` | string | default `Benign` |
| `valid_ranges` | object of list of any | Values outside a range become missing |
| `infinite_values` | `missing` | default `missing` |
| `missing_values` | `median` \| `drop_rows` | default `median` |
| `drop_repeated_rows` | boolean | default `True` |
| `drop_conflicting_rows` | boolean | default `True` |
| `exclude_features` | list of string |  |
| `drop_constant_features` | boolean | default `True` |
| `drop_identical_features` | boolean | default `True` |
| `scaling` | `none` \| `standard` | default `standard` |
| `target_rows` | integer \| null | None uses every eligible row; min 10.0; default `600000` |
| `benign_share` | number | above 0.0; default `0.5` |
| `ratios` | [SplitRatios](#splitratios) | default `{'train': 0.7, 'validation': 0.15, 'test': 0.15}` |
| `chunk_rows` | integer | min 1.0; default `2000` |
| `min_chunks_per_label` | integer | min 3.0; default `20` |
| `seed` | integer | min 0.0; default `20261214` |

### PreviewOut

| Field | Type | Notes |
| --- | --- | --- |
| `dataset_id`* | string (uuid) |  |
| `version`* | integer |  |
| `offset`* | integer |  |
| `limit`* | integer |  |
| `row_count`* | integer \| null |  |
| `columns`* | list of string |  |
| `types_final`* | boolean |  |
| `rows`* | list of object |  |

### ProfileOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `dataset_version_id`* | string (uuid) |  |
| `job_id`* | string (uuid) \| null |  |
| `profiler_version`* | string |  |
| `profile`* | object |  |
| `created_at`* | string (date-time) |  |

### ReanalysisIn

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string \| null | max length 200 |
| `capture_id` | string (uuid) \| null |  |
| `dataset_version_id` | string (uuid) \| null |  |
| `model_version_id` | string (uuid) \| null | Null uses the model of the baseline again |
| `baseline_run_id` | string (uuid) \| null | Null uses the first completed run of the source |

### ReanalysisOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `status`* | string |  |
| `error_message`* | string \| null |  |
| `job_id`* | string (uuid) \| null |  |
| `capture_id`* | string (uuid) \| null |  |
| `dataset_version_id`* | string (uuid) \| null |  |
| `source_sha256`* | string |  |
| `baseline_run_id`* | string (uuid) |  |
| `run_id`* | string (uuid) \| null |  |
| `model_version_id`* | string (uuid) |  |
| `feature_schema_id`* | string (uuid) |  |
| `created_at`* | string (date-time) |  |
| `completed_at`* | string (date-time) \| null |  |
| `preprocessing`* | object |  |
| `comparison`* | object \| null |  |

### ReanalysisSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `status`* | string |  |
| `error_message`* | string \| null |  |
| `job_id`* | string (uuid) \| null |  |
| `capture_id`* | string (uuid) \| null |  |
| `dataset_version_id`* | string (uuid) \| null |  |
| `source_sha256`* | string |  |
| `baseline_run_id`* | string (uuid) |  |
| `run_id`* | string (uuid) \| null |  |
| `model_version_id`* | string (uuid) |  |
| `feature_schema_id`* | string (uuid) |  |
| `created_at`* | string (date-time) |  |
| `completed_at`* | string (date-time) \| null |  |

### RecordIn

| Field | Type | Notes |
| --- | --- | --- |
| `features`* | object of number \| null |  |
| `model_version_id` | string (uuid) \| null | Defaults to the active flow classifier |
| `anomaly` | boolean | Also score with the active anomaly detector; default `False` |

### ReplayIn

| Field | Type | Notes |
| --- | --- | --- |
| `capture_id`* | string (uuid) |  |
| `speed` | number \| null | 1 keeps the original timing; null is as fast as possible; above 0.0; max 1000.0 |

### ReplayValidation

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 200 |
| `kind`* | `replay` |  |
| `capture_id`* | string (uuid) |  |
| `model_version_id` | string (uuid) \| null | A registered capture model; null uses the active one |
| `rule_version_ids` | list of string (uuid) \| null | Null uses all enabled rules; max items 50 |
| `labels` | list of [LabelRule](#labelrule) | The first match decides; max items 50; default `[]` |
| `unlabelled_is_benign` | boolean | default `False` |

### ReportIn

| Field | Type | Notes |
| --- | --- | --- |
| `kind`* | `dataset_profile` \| `model_evaluation` \| `model_comparison` \| `capture` \| `session` \| `alerts` \| `investigation` \| `incident` \| `validation` \| `reanalysis` |  |
| `format`* | `pdf` \| `csv` |  |
| `record_id` | string (uuid) \| null |  |
| `parameters` | object | default `{}` |

### ReportOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `kind`* | string |  |
| `format`* | string |  |
| `title`* | string |  |
| `parameters`* | object |  |
| `details`* | object |  |
| `file`* | [FileOut](#fileout) |  |
| `created_at`* | string (date-time) |  |

### RetentionPreviewIn

| Field | Type | Notes |
| --- | --- | --- |
| `categories` | list of string \| null | min items 1; max items 20 |

### RetentionRunIn

| Field | Type | Notes |
| --- | --- | --- |
| `categories` | list of string \| null | min items 1; max items 20 |
| `confirmation`* | string | The code of the preview that you checked; max length 16 |

### RetentionRunOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `policies`* | list of object |  |
| `result`* | object |  |
| `archive_file_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |

### RowSelection

Labelled rows of CIC-IDS-Collection. Training rows cannot be chosen.

| Field | Type | Notes |
| --- | --- | --- |
| `subset` | `validation` \| `test` | default `validation` |
| `classes` | list of string \| null | Broad attack classes; null means all; min items 1; max items 50 |
| `labels` | list of string \| null | Detailed labels; narrows the classes further; min items 1; max items 50 |
| `include_benign` | boolean | Needed to measure false positives; default `True` |
| `rows_per_label` | integer | min 1.0; max 20000.0; default `500` |
| `seed` | integer | min 0.0; max 2147483647.0; default `7` |

### RuleDefinitionIn

| Field | Type | Notes |
| --- | --- | --- |
| `definition`* | object |  |

### RuleEdit

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string \| null | max length 120 |
| `description` | string \| null | max length 20000 |
| `severity` | `info` \| `low` \| `medium` \| `high` \| `critical` \| null |  |
| `definition` | object \| null |  |
| `change_note` | string \| null | max length 2000 |

### RuleIn

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 120 |
| `description` | string | max length 20000; default `` |
| `severity`* | `info` \| `low` \| `medium` \| `high` \| `critical` |  |
| `definition`* | object | A flow or window rule; GET /rules/fields describes the format |
| `change_note` | string \| null | max length 2000 |

### RuleOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `kind`* | string |  |
| `status`* | string |  |
| `current_version`* | integer |  |
| `current`* | [RuleVersionOut](#ruleversionout) |  |
| `created_at`* | string (date-time) |  |
| `updated_at`* | string (date-time) |  |
| `versions`* | list of [RuleVersionOut](#ruleversionout) |  |

### RuleReference

| Field | Type | Notes |
| --- | --- | --- |
| `rule_id`* | string (uuid) |  |
| `name`* | string |  |
| `version`* | integer |  |
| `content_hash`* | string |  |
| `definition`* | object |  |

### RuleStatusIn

| Field | Type | Notes |
| --- | --- | --- |
| `status`* | `enabled` \| `disabled` \| `archived` |  |

### RuleSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `kind`* | string |  |
| `status`* | string |  |
| `current_version`* | integer |  |
| `current`* | [RuleVersionOut](#ruleversionout) |  |
| `created_at`* | string (date-time) |  |
| `updated_at`* | string (date-time) |  |

### RuleTestIn

| Field | Type | Notes |
| --- | --- | --- |
| `candidates`* | list of [Candidate](#candidate) | min items 1; max items 5 |
| `selection` | [TestSelection](#testselection) | default `{'capture_ids': [], 'session_ids': []}` |

### RuleVersionOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `version`* | integer |  |
| `description`* | string |  |
| `severity`* | string |  |
| `definition`* | object |  |
| `content_hash`* | string |  |
| `change_note`* | string \| null |  |
| `created_at`* | string (date-time) |  |

### RulesValidation

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 200 |
| `kind`* | `rules` |  |
| `candidates`* | list of [Candidate](#candidate) | min items 1; max items 5 |
| `rows` | [RowSelection](#rowselection) \| null | Test flow rules on labelled dataset rows |
| `flows` | [FlowSelection](#flowselection) \| null | Test rules on stored flows |
| `labels` | list of [LabelRule](#labelrule) | max items 50; default `[]` |
| `unlabelled_is_benign` | boolean | default `False` |

### SavedSearchIn

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 120 |
| `description` | string | max length 20000; default `` |
| `query`* | [HuntQuery](#huntquery) |  |

### SavedSearchOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `description`* | string |  |
| `query`* | object |  |
| `created_at`* | string (date-time) |  |
| `updated_at`* | string (date-time) |  |

### SchemaColumnIn

| Field | Type | Notes |
| --- | --- | --- |
| `name`* | string | max length 200 |
| `data_type`* | `integer` \| `float` \| `string` |  |
| `role` | `feature` \| `label` | default `feature` |
| `required` | boolean | default `True` |
| `unit` | string \| null | max length 50 |

### SchemaColumnOut

| Field | Type | Notes |
| --- | --- | --- |
| `position`* | integer |  |
| `name`* | string |  |
| `data_type`* | string |  |
| `role`* | string |  |
| `required`* | boolean |  |
| `unit`* | string \| null |  |

### SchemaView

| Field | Type | Notes |
| --- | --- | --- |
| `dataset_id`* | string (uuid) |  |
| `version`* | integer |  |
| `types_final`* | boolean | False while CSV types have not been checked on every row |
| `columns`* | list of object |  |

### SearchExecutionOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `saved_search_id`* | string (uuid) \| null |  |
| `query`* | object |  |
| `total`* | integer |  |
| `milliseconds`* | number |  |
| `created_at`* | string (date-time) |  |

### SessionOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `kind`* | string |  |
| `status`* | string |  |
| `interface`* | string \| null |  |
| `capture_id`* | string (uuid) \| null |  |
| `job_id`* | string (uuid) \| null |  |
| `settings`* | object |  |
| `statistics`* | object |  |
| `error_message`* | string \| null |  |
| `created_at`* | string (date-time) |  |
| `started_at`* | string (date-time) \| null |  |
| `ended_at`* | string (date-time) \| null |  |

### SplitOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `dataset_version_id`* | string (uuid) |  |
| `preprocessing_config_id`* | string (uuid) |  |
| `feature_schema_id`* | string (uuid) |  |
| `job_id`* | string (uuid) \| null |  |
| `seed`* | integer |  |
| `strategy`* | string |  |
| `train_rows`* | integer |  |
| `validation_rows`* | integer |  |
| `test_rows`* | integer |  |
| `summary`* | object |  |
| `created_at`* | string (date-time) |  |

### SplitRatios

| Field | Type | Notes |
| --- | --- | --- |
| `train` | number | above 0.0; default `0.7` |
| `validation` | number | above 0.0; default `0.15` |
| `test` | number | above 0.0; default `0.15` |

### SplitRequest

| Field | Type | Notes |
| --- | --- | --- |
| `preprocessing_config_id`* | string (uuid) |  |

### SplitVerification

| Field | Type | Notes |
| --- | --- | --- |
| `split_id`* | string (uuid) |  |
| `valid`* | boolean |  |
| `checks`* | object of boolean |  |
| `content_sha256`* | string |  |

### TestSelection

Without captures and sessions, every original analysis and live session is used.

| Field | Type | Notes |
| --- | --- | --- |
| `capture_ids` | list of string (uuid) | max items 50; default `[]` |
| `session_ids` | list of string (uuid) | max items 50; default `[]` |
| `time_from` | string (date-time) \| null |  |
| `time_to` | string (date-time) \| null |  |

### TrainingConfig

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string \| null | Model name; versions are numbered; max length 100 |
| `algorithm`* | string |  |
| `split_id`* | string (uuid) |  |
| `target` | `binary` \| `class` \| `label` | default `class` |
| `feature_set` | `full` \| `capture` | default `full` |
| `hyperparameters` | object |  |
| `transform` | `auto` \| `standard` \| `log_standard` | default `auto` |
| `class_weight` | `none` \| `balanced` \| `sqrt_balanced` | default `sqrt_balanced` |
| `train_rows` | integer \| null | Stratified subset of the training part; null uses all; min 100.0 |
| `validation` | [ValidationStrategy](#validationstrategy) | default `{'strategy': 'holdout', 'folds': 3}` |
| `calibrate` | boolean | default `True` |
| `save_model` | boolean | False keeps only the metrics, e.g. for a pilot search; default `True` |
| `seed` | integer | min 0.0; default `42` |

### TrainingRunOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `algorithm`* | string |  |
| `target`* | string |  |
| `feature_set`* | string |  |
| `split_id`* | string (uuid) |  |
| `job_id`* | string (uuid) \| null |  |
| `status`* | string |  |
| `model_version_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |
| `config`* | object |  |
| `result`* | object \| null | Validation metrics and measured resources; null until finished |
| `job`* | [JobOut](#jobout) \| null |  |

### TrainingRunSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `algorithm`* | string |  |
| `target`* | string |  |
| `feature_set`* | string |  |
| `split_id`* | string (uuid) |  |
| `job_id`* | string (uuid) \| null |  |
| `status`* | string |  |
| `model_version_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |

### ValidationError

| Field | Type | Notes |
| --- | --- | --- |
| `loc`* | list of string \| integer |  |
| `msg`* | string |  |
| `type`* | string |  |
| `input` | any |  |
| `ctx` | object |  |

### ValidationOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `kind`* | string |  |
| `status`* | string |  |
| `error_message`* | string \| null |  |
| `job_id`* | string (uuid) \| null |  |
| `model_version_id`* | string (uuid) \| null |  |
| `split_id`* | string (uuid) \| null |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |
| `started_at`* | string (date-time) \| null |  |
| `completed_at`* | string (date-time) \| null |  |
| `configuration`* | object |  |
| `results`* | object \| null |  |
| `limitations`* | list of string |  |

### ValidationResultOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | integer |  |
| `candidate`* | string |  |
| `outcome`* | string |  |
| `correct_class`* | boolean \| null |  |
| `truth`* | string \| null |  |
| `predicted`* | string \| null |  |
| `confidence`* | number \| null |  |
| `source_row`* | integer \| null |  |
| `flow_id`* | integer \| null |  |
| `details`* | object |  |

### ValidationStrategy

holdout: score once on the split's validation part. blocked_cv additionally cross-validates inside the training part, keeping neighbouring rows together.

| Field | Type | Notes |
| --- | --- | --- |
| `strategy` | `holdout` \| `blocked_cv` | default `holdout` |
| `folds` | integer | min 2.0; max 5.0; default `3` |

### ValidationSummary

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `name`* | string |  |
| `kind`* | string |  |
| `status`* | string |  |
| `error_message`* | string \| null |  |
| `job_id`* | string (uuid) \| null |  |
| `model_version_id`* | string (uuid) \| null |  |
| `split_id`* | string (uuid) \| null |  |
| `capture_id`* | string (uuid) \| null |  |
| `session_id`* | string (uuid) \| null |  |
| `created_at`* | string (date-time) |  |
| `started_at`* | string (date-time) \| null |  |
| `completed_at`* | string (date-time) \| null |  |

### VersionOut

| Field | Type | Notes |
| --- | --- | --- |
| `id`* | string (uuid) |  |
| `version`* | integer |  |
| `status`* | string |  |
| `status_message`* | string \| null |  |
| `row_count`* | integer \| null | Null until measured |
| `column_count`* | integer \| null |  |
| `file`* | [FileOut](#fileout) |  |
| `created_at`* | string (date-time) |  |
