# Implementation and verification results

Dataset: 16,000 synthetic rows; 28 numerical features plus Label; eight classes with 2,000 records each; zero missing values and duplicate records.

Selected model: XGBoost using three-fold training-only macro F1. Training/test sizes: 12,800/3,200.

| Model | Held-out accuracy | Macro F1 |
|---|---:|---:|
| Random Forest | 67.84% | 0.6782 |
| Extra Trees | 64.84% | 0.6477 |
| Decision Tree | 64.62% | 0.6462 |
| Gradient Boosting | 66.88% | 0.6694 |
| XGBoost | 70.88% | 0.7089 |
| Logistic Regression | 59.25% | 0.5862 |

## Verified

- Reproduced test accuracy from all six saved model artifacts.
- Stratified split indices are disjoint; dataset validation passed.
- Upload, complete feature retention, pagination, category filters, single/batch prediction, reordered features, missing/infinite CSV features, invalid-input rejection and deletion passed against an isolated database.
- Real SHAP predicted-class mapping and raw-margin-to-probability reconstruction passed.
- All six Streamlit pages passed AppTest navigation/rendering checks.
- Integrated Streamlit controls completed 44 successful real-handler API calls, including SHAP, full CSV export and PDF download.
- PDF rendered to three pages and visually inspected; SHAP plots visually inspected.
- Live FastAPI health, investigation history and Streamlit health returned HTTP 200.
- Existing rf_model.pkl preserved; database changes are additive. New migrations create a SQLite backup before altering existing tables.

## Limits

- Live browser visual inspection was blocked because Computer Use could not reliably determine Chrome?s current URL. AppTest is not a substitute for pixel-level browser review; responsive appearance and absence of visual flicker are not claimed as browser-verified.
- Synthetic evaluation is not evidence of real-world cybersecurity effectiveness. Flow metadata cannot reliably identify SQL injection or XSS.
- Old 20-feature sample files are preserved; they do not meet the new model schema. Download the compatible sample on Upload.
- Legacy database flows without original features cannot receive retrospective SHAP explanations.
- The local .venv inherits system packages. pip check reports an unrelated pre-existing torch/setuptools constraint; ThreatScope does not use torch and its integration checks pass. A fresh environment installed from requirements.txt avoids inherited packages.
