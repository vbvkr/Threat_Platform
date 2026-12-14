# Known limitations

State of the mid-term version, 2026-12-14. For users, reviewers and later developers.

## Not tested

| Subject | Reason |
| --- | --- |
| Live capture from a real network card | Npcap is not installed on the development computer. The steps after the capture were tested with generated packets |
| Packet loss under load and long live sessions | Same reason |
| Detection quality on real traffic | No labelled real capture is available |
| First installation on a fresh computer | Only the development computer was available |
| Browsers other than Edge | The automated tests use Edge |
| GPU training | Available as an option, not used for the results |

## Detection

- **Infiltration is unreliable** (test F1 0.44) and causes 2,063 of the 2,115 false alarms of the active file model.
- **SYN scans look benign to the capture model.** Built-in checks find fast scans only.
- Port scan predictions of the capture model have a precision of 0.52 on the test rows.
- In the generated demonstration capture, the classifier misses all 61 brute-force flows on port 22. No built-in check covers this; an analyst rule can.
- The limits of the built-in checks were chosen by judgement. Backups, monitoring and browsers can trigger them.
- The anomaly detectors find few attacks at their strict limit: 12% to 19% on the test rows.
- Payload is not analysed, except names that some protocols state openly. Only TCP and UDP flows are scored.
- A flow is scored when it ends, so alerts of long connections come late.
- DoS-Heartbleed (2 test rows) and Webattack-SQLi (16) have too few rows for a conclusion.

## Use

- **There is no login.** Everyone who can use this Windows account can use the platform. The owner of a case is free text.
- One job runs at a time. Training blocks validation, uploads of captures and re-analysis until it ends or is cancelled.
- A host belongs to one capture or session. The same address in two captures is two hosts.
- Cases cannot be deleted. They can be closed. Open cases protect the records they use.
- Large reports and rule tests run inside the request and can take seconds.
- In re-analysis, the list of earlier results offers the newest 200 runs.
- Only the first 5,000 rows of a scored file can be opened and explained directly. The complete result can be downloaded as CSV or Parquet.
- The interface works from 420 pixels width. Wide tables scroll sideways there; a desktop screen is the intended size.

## Technical

- The browser tests copy the database as a template. Stop the platform before running them.
- The web interface shows sizes and times as the browser formats them; stored times are UTC.
- The older Streamlit application ThreatScope has its own model, trained on synthetic data. Its results must not be compared with those of the platform.
