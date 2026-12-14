# Mid-term demonstration guide

For the person who presents ThreatPlatform. Three paths of 5 to 10 minutes each. None of them trains a full model.

## The demonstration files

`python -m app.demo` writes them to the folder `demo`. They have fixed content, so every presentation shows the same data.

| File | Content | Real or generated |
| --- | --- | --- |
| `cic-demo-labelled.csv` and `.parquet` | 2,318 original rows of CIC-IDS-Collection with labels | Real rows, from the validation part. Never training rows |
| `cic-demo-unlabelled.csv` | The same rows without labels | Real rows |
| `incompatible-schema.csv` | 400 rows with half of the columns | Real rows, cut on purpose |
| `generated-office-traffic.pcap` | 956 flows of an invented office | **Generated.** Sizes and times come from dataset rows; addresses, ports and names are invented |

Say this clearly: the capture shows the workflow. It does **not** measure detection quality on real traffic. The validation rows helped to choose the settings, so the results on
the CSV file are a demonstration and not a test result.

What was put into the generated capture:

| Activity | From | To | Flows |
| --- | --- | --- | --- |
| Port scan | 10.20.0.66 | 10.20.0.10 | 160 |
| Denial of service | 203.0.113.99 | 10.20.0.20 | 260 |
| Password guessing | 10.20.0.66 | 10.20.0.30, port 22 | about 60 |
| Regular contact with an outside address | 10.20.0.43 | 198.51.100.77, port 8080 | 50 |
| Ordinary traffic | Other hosts | | The rest |

## Before the presentation

1. Run `powershell -ExecutionPolicy Bypass -File scripts\start.ps1`. The browser opens <http://127.0.0.1:3000>.
2. Check that the Command Centre shows 956 observed flows. The two records starting with "DEMO" are already loaded. If they are missing, run
   `..\.venv\Scripts\python.exe -m app.demo load` in `backend`.
3. Check that the button at the top right says "Ready".

**Uploading the same file twice is refused on purpose.** The labelled CSV and the capture are already stored. To show an upload, use
`cic-demo-labelled.parquet`, or delete the DEMO record on its page first. Deleting the capture also removes its flows and alerts.

## Path 1: dataset and machine learning

| Step | Do | Point out |
| --- | --- | --- |
| 1 | **Datasets**: upload `incompatible-schema.csv`, tab **Model compatibility**, **Check compatibility** | The platform names the missing columns and refuses to guess them |
| 2 | **Datasets**: upload `cic-demo-labelled.parquet` | Profile and class distribution |
| 3 | **Score with a model**, label column `ClassLabel`, **Start scoring** | Accuracy 0.9573 and macro-F1 0.8924 were measured on these rows |
| 4 | Tab **Rows**: filter a class and open a row. **Explain with SHAP**, then **LIME** | The explanation describes the model, not proof of an attack |
| 5 | **Model Comparison** | Real test results of ten models. The active one was chosen on validation rows |
| 6 | **Model Training**: set "Rows used" to 20000 and start a LightGBM run | Took about 20 seconds here. The result is a candidate; the active model does not change |
| 7 | **Model Registry**: open `lightgbm-class-full` | Infiltration has an F1 of only 0.44. Showing this is better than being asked |

## Path 2: network monitoring

Live capture needs Npcap, which is not installed on the development computer. The replay is the planned alternative and uses the same steps after the capture.

| Step | Do | Point out |
| --- | --- | --- |
| 1 | **PCAP Analysis**: open the DEMO capture | Flows, predictions and detections from packets |
| 2 | **Live Monitoring** | The page says honestly that the driver is missing |
| 3 | Under **Replay a stored capture**, choose the capture and press **Start the replay** | Flows appear while the file is read. No packet is sent |
| 4 | Open **Alerts** | The number of alerts did not change: replays never create alerts |
| 5 | **Network Traffic** and **Topology**: choose the capture | Only observed hosts and names |
| 6 | Open host 10.20.0.66 | It scanned one host and contacted port 22 of another. It has no name, and the platform does not invent one |

If Npcap is available: choose an interface, confirm the permission, start, open a few web pages, and stop. Use only a network that you are allowed to monitor. Try this before
the presentation, because it was never tested.

## Path 3: complete security operations workflow

| Step | Do | Point out |
| --- | --- | --- |
| 1 | **Alerts**: filter the source **Behaviour check** and open the port scan | Measured value and limit, and the flows behind it |
| 2 | **Attack Correlation** | 454 alerts become 13 groups |
| 3 | **Threat Hunting**: condition destination port = 22, **Search** | The password guessing that the **classifier missed** |
| 4 | **Detection Rules**, create: destination port = 22 and source in network `10.20.0.64/26`. Save as draft, **Test**, **Run the test** | The analyst closes the gap. The test creates no alerts |
| 5 | **Enable** the rule | It applies to traffic analysed from now on |
| 6 | Back to the port scan alert: **Investigate**, then **Open investigation** | The alert and its context are linked |
| 7 | **Start work**, add a note and a finding, **Attach a file**, **Check** | Findings are the analyst's own. The checksum proves that the file is unchanged |
| 8 | **Escalate**, then **Resolve** the incident with a reason | The history cannot be edited |
| 9 | **Security Reports**, **New report**, type Incident, PDF | The report names its sources, model versions and limits |
| 10 | **Re-analysis** of the capture with `random-forest-class-capture` | 39 of 956 predictions change; 95.92% agree |

Cases cannot be deleted. Rehearse on a copy if the database should stay clean: stop the platform and run `node tests/run.mjs --serve` in `frontend`. The copy is at
<http://localhost:3100> and starts without demonstration records.

## Measured on the generated capture

Validation Lab, with the planted activities as truth. 530 attack flows, 426 ordinary flows.

| Detector | Attacks found | False alarms |
| --- | --- | --- |
| Classifier | 83.6% (precision 99.6%) | 2 flows |
| Port fan-out check | 30.2%; it only looks for scans | |
| Unanswered connections check | 46.0% | |
| Regular contact check | 9.4% | |
| Anomaly detector | 0% | 5 flows |

The classifier found 100% of the scan, 90.4% of the denial of service and **none** of the password guessing.

## Likely questions

| Question | Answer |
| --- | --- |
| Does it work on our network? | Unknown. All model results come from laboratory data |
| Why is LightGBM active if another model has a higher test value? | The choice was made on validation rows. Choosing by the test rows would spoil them |
| Why are all servers local? | The platform has no login yet, so it must not be reachable from outside |
| Does it block attacks? | No. It observes and documents |
