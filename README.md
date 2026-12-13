# ThreatScope

FastAPI + Streamlit research platform with a purpose-built 16,000-flow synthetic dataset, six evaluated classifiers and genuine multiclass SHAP explanations.

## Install (Windows, Python 3.11)

Run from this directory (the inner `threat-platform` directory):

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The old `venv` folder references a different computer. Use `.venv` instead. Existing `backend/artifacts/rf_model.pkl` and its metadata are preserved. The backend selects `best_model.pkl` when available and otherwise retains the legacy fallback.

## Run

Open two terminals in this directory:

```powershell
.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
.venv\Scripts\python.exe -m streamlit run app/Home.py
```

Open http://localhost:8501. API documentation: http://localhost:8000/docs. `THREATSCOPE_API_URL` can override the frontend API origin.

## Reproduce dataset, training and explanations

```powershell
.venv\Scripts\python.exe -m ml.generate_dataset
.venv\Scripts\python.exe -m ml.dataset_analysis
.venv\Scripts\python.exe -m ml.train
.venv\Scripts\python.exe -m ml.shap_analysis
.venv\Scripts\python.exe -m ml.export_charts
.venv\Scripts\python.exe -m ml.verify
.venv\Scripts\python.exe -m ml.verify_ui
.venv\Scripts\python.exe -m ml.verify_flow_ui
```

`ml.compare_models` invokes the same training/comparison pipeline; it is an alternative entry point, not a required second training pass. Restart the backend after retraining so cached prediction and SHAP resources reload together.

## Outputs

- `datasets/threatscope_dataset.csv`: 16,000 rows, 28 predictors, `Label` target.
- `datasets/dataset_documentation.md`, `dataset_summary.json`, `class_distribution.csv`: methodology and measured validation.
- `ml/results/`: evaluation JSON, comparison and classification-report CSVs, split indices, interactive chart HTML, SHAP plots and rankings.
- `backend/artifacts/`: six classifier bundles, selected `best_model.pkl`, and `best_model_metadata.json`.

Every bundle contains preprocessing, ordered features and the mapping from encoded model class IDs to eight human-readable categories. Never load pickle files from untrusted sources.

## Application behaviour

Uploads accept UTF-8 CSV, at most 50 MB / 20,000 rows. All 28 named features are required; extra columns are ignored. Training-fitted median imputation handles missing/nonfinite CSV values. Single-record JSON endpoints require finite numeric inputs. New investigations retain all flows and original feature measurements. Existing SQLite records are preserved through an additive migration; old flows without measurements cannot be explained retrospectively.

Investigation summaries cover the complete upload; flow pagination and category filters never change those totals. Complete CSV export contains all retained records. Reports preview up to 30 records and include complete summary counts. Risk is a transparent malicious-share heuristic, not validated incident severity. Report and flow SHAP explanations use the current deployment, explicitly distinguishing legacy stored predictions where appropriate.

## Scientific scope

**All reported evaluation metrics are synthetic-data results. They do not establish real-world cybersecurity effectiveness.** Flow metadata alone cannot reliably detect SQL injection or XSS. Deployment selection uses training-only three-fold macro F1; held-out test accuracy is descriptive. See dataset documentation for assumptions and limitations.

Flow risk distributions use 100 ? (1 ? predicted Normal Traffic probability), grouped with the documented triage thresholds. This uncalibrated heuristic is separate from case risk (the fraction of malicious predictions). Original `sample_traffic.csv` and `ddos_attack.csv` use the legacy 20-feature schema and are preserved; use the new download on Upload for the 28-feature model. Missing required features are rejected rather than fabricated.
