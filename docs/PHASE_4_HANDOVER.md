# Phase 4 handover: web interface and integration

For the developer who continues after the mid-term review. Written on 2026-12-14.

## Result

ThreatPlatform has a complete web interface on the real API: 29 menu pages, the rule builder and 18 detail pages, without sample data or placeholder pages. Scripts for setup, start, stop
and migration were added, as well as demonstration data, browser tests and the documentation.

Start here: [ARCHITECTURE.md](ARCHITECTURE.md#web-interface-frontend) for the structure, [TESTING.md](TESTING.md) for the checks, and
[INSTALLATION.md](INSTALLATION.md) for running it.

## Pages

| Group | Pages |
| --- | --- |
| Overview | Command Centre |
| Data and traffic | Datasets, File Analysis, PCAP Analysis, Flow Inspector |
| ML intelligence | Model Training, Experiments, Model Comparison, Model Registry, Explainable AI, Anomalies, Model Performance |
| Network operations | Live Monitoring, Network Traffic, Asset Inventory, Topology |
| Detection engineering | Detection Rules, Rule Testing, Validation Lab |
| Security operations | Alerts, Threat Hunting, Attack Correlation, Threat Timeline, Investigations, Incidents |
| History and reporting | Historical Analysis, Re-analysis, Security Reports, Retention |

[screenshots/](screenshots/) has 30 pictures of the running platform with the demonstration data.

## Changes in the backend

The modules of Phases 1 to 3 were kept. These changes were needed for the interface:

| Change | Reason |
| --- | --- |
| Flows in lists carry `predicted`, `confidence` and `is_anomaly` | Lists would have needed one request per row |
| `/flows` accepts `time_from` and `time_to` | Opening the flows behind a chart |
| Analytics: more filters, and an automatic interval | One filter bar for the whole Command Centre |
| `/inference/runs/{id}/download?format=csv` | Results could only be downloaded as Parquet |
| Titles of window alerts are readable sentences | They showed internal field names |
| `python -m app.api_reference --openapi` | Source of the generated TypeScript types |
| `python -m app.demo` and `app.sandbox` | Demonstration data; a separate copy for browser tests |

There is no new migration. The database revision is still `0003`.

## Scripts

| Script | Purpose |
| --- | --- |
| `scripts/setup.ps1` | Prepares the computer; can be repeated |
| `scripts/migrate.ps1` | Backup and update of the database |
| `scripts/start.ps1`, `stop.ps1` | Start and stop; only on 127.0.0.1; a running job is protected |
| `frontend/tests/run.mjs` | Browser tests on the copy |
| `frontend/tests/tools/` | Screenshots and time measurements |

## Architecture decisions

D26 to D32 in [DECISIONS.md](DECISIONS.md).

## Things that can surprise you

- **Stop the platform before the browser tests.** PostgreSQL copies a database only if nobody is connected to it.
- `npm run dev` and `start.ps1` both use port 3000.
- Ending `npm run dev` from another program can leave `node` processes behind. Check port 3000.
- After a change of the API, run `npm run api`. Otherwise the types are old.
- Next.js 16 differs from older versions. Read the guides in `frontend/node_modules/next/dist/docs/`.
- The PowerShell scripts must contain only ASCII characters.
- `demo/` is not in Git. Create the files with `python -m app.demo`.

## State of the database

The real database contains the registered models and two demonstration records: *DEMO generated office traffic* (one capture with 454 alerts) and *DEMO labelled CIC
rows* (one dataset with its result). Both can be deleted on their pages. There are no cases, rules or other test records.

## Open

[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) lists everything. The most important point is live capture on a real network card: it was never tested.

## Next stage

It needs a separate order after the review. Nothing of it was prepared or started: language models, RAG, MITRE ATT&CK, external threat intelligence, accounts, agents.
