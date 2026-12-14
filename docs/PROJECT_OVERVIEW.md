# Project overview

For readers who meet ThreatPlatform for the first time, such as reviewers of the mid-term version.

ThreatPlatform detects and investigates threats in general network traffic. It runs completely on one Windows computer. It learns from one
public dataset, CIC-IDS-Collection, analyses traffic files and packet captures, and gives an analyst the tools to judge and document what was found.

![System architecture](diagrams/system-architecture.png)

## What it does

| Area | Functions |
| --- | --- |
| Data | Upload and profile CSV and Parquet files; check whether a file fits a model |
| Models | Train, compare, register and activate classifiers and anomaly detectors; explain predictions with SHAP and LIME |
| Network | Analyse PCAP files, replay them, watch a live interface (needs Npcap); hosts and topology |
| Detection | Model classes, anomaly scores, analyst rules and built-in checks, each kept separate; rule tests and a Validation Lab |
| Response | Alerts, threat hunting, correlation, timeline, investigations, incidents and evidence |
| Records | Historical analysis, re-analysis with another model, PDF and CSV reports, controlled retention |

## Main results

All values were measured. The test rows were used once per model.

| Model in use | Features | Accuracy | Macro-F1 | Benign rows flagged |
| --- | --- | --- | --- | --- |
| `lightgbm-class-full`, for records and files | 52 | 0.9597 | 0.9148 | 4.7% |
| `lightgbm-class-capture`, for packet captures | 36 | 0.9366 | 0.8402 | 6.3% |

These are results on laboratory data from the same collection as the training rows. Quality on other networks is unknown. The class Infiltration is
recognised poorly (F1 0.44). See [ML_METHODOLOGY.md](ML_METHODOLOGY.md) and [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Technology

| Layer | Used |
| --- | --- |
| Web interface | Next.js, React, TypeScript, Tailwind CSS, Radix components in the shadcn/ui style, Framer Motion, ECharts, Cytoscape.js |
| API | FastAPI, SQLAlchemy, Alembic, WebSockets |
| Data | PostgreSQL; Parquet files for large results |
| Machine learning | LightGBM, XGBoost, CatBoost, scikit-learn, SHAP, LIME |
| Network | Scapy for dissection and live packets; its own flow builder |

## Principles

- Nothing is invented. Unknown values are shown as unknown, with the reason where one exists.
- A class probability, an anomaly score and a rule count are never combined into one number.
- A prediction is not proof. Only an analyst confirms a threat.
- Replays, rule tests and validation never create alerts.
- The platform never sends packets and never blocks traffic.

## Not part of the mid-term version

Accounts and login, language models, RAG, MITRE ATT&CK mapping, external threat intelligence and agents.
The original Streamlit application ThreatScope is still in the repository and works separately.
