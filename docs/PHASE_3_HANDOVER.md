# Phase 3 handover: security operations backend

State on 2026-12-14. This document explains behaviour and rules. The exact contracts are in two files made from the real backend:

- [API_REFERENCE.md](API_REFERENCE.md): every endpoint, parameter, body and answer, generated from the running code.
- [API_EXAMPLES.md](API_EXAMPLES.md): recorded answers, including the free-form JSON objects that a schema cannot describe.

All paths below start with `/api/v1`. No web interface was built. That is Phase 4.

## Implemented modules

| Area | Endpoints | Code in `backend/app` |
| --- | --- | --- |
| Detection engine | `/detections`, `/detections/runs`, `/detections/policy` | `detection/engine.py`, `policy.py`, `builtin.py` |
| Rule workbench and rule tests | `/rules`, `/rules/tests` | `detection/rules.py`, `conditions.py`, `services/rules.py` |
| Alerts and groups | `/alerts`, `/alert-groups` | `services/alerts.py` |
| Passive hosts | `/hosts` | `services/assets.py`, `network/identity.py` |
| Topology | `/topology` | `services/topology.py` |
| Threat hunting | `/hunting` | `services/hunting.py` |
| Investigations and incidents | `/investigations`, `/incidents` | `services/cases.py` |
| Timeline | `/timeline` | `services/timeline.py` |
| Validation Lab | `/validation-runs` | `services/validation.py` |
| Historical re-analysis | `/historical-analyses` | `services/reanalysis.py` |
| Analytics and command centre | `/analytics` | `services/analytics.py` |
| Retention | `/retention` | `services/retention.py` |
| Reports | `/reports` | `services/reports.py` |

`/api/investigations` (without `v1`) is a different, older thing: CSV analyses of the Streamlit application. Do not mix them.

## Detection engine

The engine runs automatically after a capture analysis, during a live session and during a replay. Each source produces its own
detections. Scores are never combined.

| `source` | Made by | `confidence` | `score` and `threshold` | Severity |
| --- | --- | --- | --- | --- |
| `model` | Active capture classifier | Class probability | null | By class, one level lower below 0.70 confidence |
| `anomaly` | Active anomaly detector | null | Anomaly score and its threshold | Always low |
| `flow_rule` | Analyst rule on one flow | null | null | Chosen by the author |
| `window_rule` | Analyst rule over time | null | First measured value and its limit | Chosen by the author |
| `behaviour` | Built-in check | null | First measured value and its limit | Fixed per check |
| `statistic` | Built-in check | null | Measured value and its limit | Always info |

Severity is the suggested urgency of a review, not a probability. Model classes: DDoS, DoS, Botnet and Infiltration are high; Webattack and
Bruteforce medium; Portscan low. `critical` is only used by rules and analysts. `GET /detections/policy` returns all of this, so
the interface should read it from there.

### Built-in checks

These are heuristics with fixed limits, **not attack signatures**. Backups, monitoring and browsers can trigger them.

| Name | Condition | Severity |
| --- | --- | --- |
| `port-fan-out` | 30 or more destination ports between two hosts in 60 s | medium |
| `host-fan-out` | 30 or more destinations on one port in 60 s | medium |
| `unanswered-connections` | 30 or more TCP flows with SYN and no answer between two hosts in 60 s | low |
| `regular-contact` | 10 or more flows to one port, median interval at least 5 s, variation at most 10% | low |
| `volume-peak` | One minute with at least 5 times the median volume and far outside its spread; needs 10 minutes of traffic | info |

`regular-contact` and `volume-peak` run once, at the end of a capture or session.

### Which processing creates what

| Processing | Detections | Alerts | Counted in analytics |
| --- | --- | --- | --- |
| Capture analysis, live session | yes | yes, above info | yes |
| Replay | yes, `origin: replay` | no | no |
| Rule test, validation run | no detections of their own | no | no |
| Historical re-analysis | no | no | no |

Validation runs of kind `replay` use a replay session, so that session has replay detections.

### Repeated processing and failures

- A detection has a fingerprint of its detector version, context and traffic. Processing the same data again updates it and adds
  neither a second detection nor a second alert. `POST /detections/runs` does this on purpose, for example after enabling a rule.
- Rules are read when processing starts. Changes during a live session apply to the next session.
- If detection fails, the traffic and predictions are still stored. The detection run is `failed` with a message, and
  `details.detections.error` of the capture is set. Show this; it means that detections are missing.

## Rules

### Schema

```json
{"kind": "flow", "match": {"all": [
  {"field": "dst_port", "op": "eq", "value": 23},
  {"not": {"field": "dst_ip", "op": "in_subnet", "value": "10.0.0.0/8"}}]}}
```

```json
{"kind": "window", "filter": {"field": "dst_port", "op": "eq", "value": 22},
 "group_by": ["src_ip", "dst_ip"], "window_seconds": 60, "step_seconds": null,
 "conditions": [{"metric": "count", "op": "gte", "value": 20}]}
```

- A condition is a comparison, `{"all": [...]}`, `{"any": [...]}` or `{"not": {...}}`. At most 5 levels, 50 comparisons and 500 list values.
- `GET /rules/fields` returns the 59 allowed fields with type, operators and description, plus limits and examples. Build the editor
  from it. Unknown fields and operators are refused. Nothing is executed as code or SQL.
- `group_by`: 1 to 4 of `host`, `src_ip`, `dst_ip`, `src_port`, `dst_port`, `protocol`. `host` counts a flow for both addresses and excludes the two address keys.
- Window conditions: `count`, `distinct` (address, port or protocol) or `sum` (numeric field), with `gte` or `gt`. All must hold.

### Missing values

A comparison with an unavailable value is *undetermined*. It never matches, and its negation does not match either. Such flows are counted in
`undetermined`. A missing port is therefore never evidence of an attack.

### Windows

- A flow belongs to a window through its start time. Windows are aligned to the UTC epoch, so repeated processing gives equal windows.
- Windows are adjacent by default. Activity across a border can then be split between two. `step_seconds` creates up to 12
  overlapping steps and avoids this.
- Every capture and session is evaluated alone.

### States and versions

| State | Next states |
| --- | --- |
| `draft` | enabled, archived |
| `enabled` | disabled, archived |
| `disabled` | enabled, archived |
| `archived` | disabled |

- Changing the definition, severity or description adds a version. Old versions are never changed and can be made current again.
- Renaming adds no version. The kind of a rule is fixed.
- A rule with detections cannot be deleted (`rule_in_use`), only archived.

### Rule tests

`POST /rules/tests` runs up to 5 candidates on at most 200,000 stored flows and answers immediately. A candidate is a saved version or an
unsaved `definition`, with optional `thresholds` to compare limits. The result lists matches, examples and the differences to the first
candidate. Tests never create detections or alerts.

## Alerts

Each detection above info has at most one alert.

| State | Next states |
| --- | --- |
| `new` | acknowledged, investigating, resolved, false_positive |
| `acknowledged` | investigating, resolved, false_positive |
| `investigating` | acknowledged, resolved, false_positive |
| `resolved`, `false_positive` | investigating |

- `resolved` and `false_positive` need a `note`.
- Linking an alert to a case makes it `investigating`.
- A false positive of the model also becomes feedback on the prediction. Feedback never trains a model.
- `POST /alerts/status` changes up to 1,000 alerts, all or none.

**Groups** collect alerts of the same context, detector, detection type, source and destination, at most 15 minutes apart. A shared attack
class alone never joins alerts. `GET /alert-groups/{id}` also returns `related_groups`, which share an address and are shown, not merged.

## Hosts and topology

- A host is an address within one capture or live session. The same address elsewhere is another entry. Replays create no hosts.
- MAC addresses come from Ethernet and ARP; names from DNS, mDNS and DHCP. Each has its `source`, times and count. Operating systems and
  services are never guessed. `service_hint` is only the usual service of a port number.
- The MAC address of a remote host usually belongs to the local router. The host detail says how many addresses share a MAC.

`GET /topology` needs `capture_id` or `session_id`. Its `elements` can be given to Cytoscape.js without changes:

```text
elements.nodes[].data  id, label, host_id, hostnames[], mac_addresses[], flows, wire_bytes, detections, highest_severity
elements.edges[].data  id, source, target, flows, packets, wire_bytes, protocols[], first_seen, last_seen,
                       detections, suspicious_flows, highest_severity, sample_flow_ids[]
total_edges, shown_edges, truncated, context, centre, depth, note
```

Edges point from the sender of the first packet. The busiest edges come first. With `truncated: true`, say that the graph is incomplete. Node totals cover
only the shown edges. Dataset rows have no addresses and therefore no topology.

`GET /hunting/connections/{kind}/{id}` returns the same shape for connected records. Node `data` holds `id` (such as `flow:455`), `kind`, `record_id`
and `label`; edges have a `label`. `truncated` there lists the record kinds that were cut.

## Threat hunting

```json
{"query": {"entity": "flows", "where": {"all": [{"field": "dst_port", "op": "eq", "value": 22}]},
           "sort": "started_at", "order": "desc", "include_replays": false},
 "page": 1, "page_size": 25}
```

- `entity` is `flows`, `detections`, `alerts` or `hosts`. `where` uses the condition language of the rules. Every value is a bound SQL parameter.
- `GET /hunting/fields` returns fields, operators and sort columns per entity.
- Negative operators on `ip`, `port`, `severity` and other fields with several values mean that *none* of the values matches.
- Searches can be saved, updated and run. Executed searches appear in `/hunting/history`.
- `POST /hunting/export` returns CSV with at most 50,000 rows. The header `X-Export-Truncated` says whether rows are missing.

## Investigations and incidents

Both have notes, findings, links, evidence and history. They share one number sequence: INV-0001, INC-0002.

| Investigation state | Next states |
| --- | --- |
| `open` | in_progress, resolved |
| `in_progress` | open, resolved |
| `resolved` | in_progress, closed |
| `closed` | in_progress |

| Incident state | Next states |
| --- | --- |
| `open` | in_progress, contained, resolved |
| `in_progress` | contained, resolved |
| `contained` | in_progress, resolved |
| `resolved` | in_progress, closed |
| `closed` | in_progress |

- The detail answer contains `allowed_statuses`. Build the buttons from it.
- `resolved` needs a `resolution`. Closed cases cannot be edited until they are reopened. Cases cannot be deleted.
- `contained` records a decision of the analyst. The platform blocks nothing on the network.
- Links: alert, flow, host and, for incidents, investigation. A `snapshot` keeps the facts if the record is removed later.
- Evidence is either a file, stored read-only and never opened or executed, or a reference to a stored record. `verify` hashes the file again.
- Findings carry a verdict. They are conclusions of a person and are kept apart from detections.
- `owner` is free text. There are no user accounts.

## Timeline

`GET /timeline` joins detections, alerts and analyst actions. `occurred_at` is the time of the traffic or action and `recorded_at` the time of
processing. `time_meaning` says which one applies. With `case_id` it shows one case; an incident includes its linked investigations.

## Validation Lab

`POST /validation-runs` starts a job. Nothing is sent to a network and no attack is generated.

| `kind` | Tests | Ground truth |
| --- | --- | --- |
| `dataset` | One classifier on validation or test rows of CIC-IDS-Collection | Dataset labels |
| `replay` | The model, rules and checks on a stored capture | Labels that the analyst gives for matching flows |
| `rules` | Rules on dataset rows or stored flows | Dataset labels or given labels |

- Results contain `attack_detection` (precision, recall, F1, false positive rate), results per label, class metrics, latency and `limitations`.
  Always show `limitations`. A metric without a denominator is `null`, not 0.
- `GET /validation-runs/{id}/results` lists checked records, mistakes first. At most 500 mistakes of each kind and 100 correct records are kept; the totals count everything.
- Training rows cannot be selected. Window rules cannot be tested on dataset rows, because these have no times or addresses (`no_timestamps`).

## Historical re-analysis

`POST /historical-analyses` scores a capture or dataset again and compares it with an earlier run. The earlier run is never changed. Models with different
classes are compared only as attack against benign (`comparison.level: attack_or_benign`). A change is a different opinion,
not an improvement. `/changes` pages through the changed records.

## Analytics

| Endpoint | Content |
| --- | --- |
| `/analytics/overview` | Command centre: traffic, predictions, anomalies, alerts, cases, monitoring state, datasets, active models, validations |
| `/analytics/trends` | Values per minute, hour, day or week; at most 1,500 points |
| `/analytics/detections` | Detections by source, type, address and severity |
| `/analytics/cases`, `/models`, `/validations` | Case numbers, model use and feedback, validation results |

A flow counts once, however many detectors reported it. `predicted_malicious` is a model opinion; `suspicious_flows` counts flows with any detection.
Dataset rows are reported separately, because they have no addresses or times.

## Retention

Every policy is off until the user enables it, and nothing runs on a timer.

1. `PUT /retention/policies/{category}` with `enabled`, `keep_days` and `action` (`archive` or `delete`).
2. `POST /retention/preview` shows counts, examples and protected records, and returns a `confirmation` code.
3. `POST /retention/runs` with this code. If the records changed since the preview, the code is refused.

Open cases protect everything they use, including the capture behind it. Models, splits, datasets and cases are never removed. Archives are
compressed JSON lines. One run removes at most 5,000 records per category.

## Reports

`POST /reports` with `kind`, `format` (`pdf` or `csv`), `record_id` and `parameters`. The answer comes when the file is ready; then use
`/reports/{id}/download`. `GET /reports/types` describes the kinds.

| Kind | Needs |
| --- | --- |
| `dataset_profile`, `model_evaluation`, `capture`, `session`, `investigation`, `incident`, `validation`, `reanalysis` | `record_id` |
| `model_comparison` | `parameters.model_version_ids` |
| `alerts` | Optional filters of the alert list in `parameters` |

The CSV holds the main table of the report. Cells that a spreadsheet would run as a formula are escaped. Reports name the model and rule versions used.

## Database changes

Migration `0003_phase3_security_operations` adds 24 tables:

- Detection: `detection_rules`, `detection_rule_versions`, `detection_runs`, `rule_executions`, `detection_events`, `detection_flows`, `alert_groups`, `alerts`
- Hosts: `hosts`, `host_observations`
- Cases: `cases`, `case_notes`, `case_findings`, `case_evidence`, `case_links`, `activity_events`
- Work: `saved_searches`, `search_executions`, `validation_runs`, `validation_results`, `historical_analyses`, `retention_policies`, `retention_runs`, `reports`

It also allows `reanalysis` as a source of inference runs and removes the column `anomaly_results.investigation_id`, which was never used. The migration stops
if that column holds data. A backup was made first, and all existing row counts were equal afterwards. The downgrade is tested.

## Test results

The complete suite is summarised in [DEVELOPMENT_PROGRESS.md](DEVELOPMENT_PROGRESS.md#tests).

**End-to-end run** on a real server with the active models and a generated capture (383 packets, 159 flows, with a 100-port SYN scan and 20 SSH
connections):

- The capture model predicted all 137 scored flows as Benign, and the anomaly detector flagged none.
- The built-in checks and two test rules reported the scan and the SSH connections: 4 alerts.
- `regular-contact` also reported harmless generated contact: 15 false positives in the replay validation.
- The alerts went through an investigation and an incident. Deleting the capture was refused while they were open.
- Dataset validation on 8,463 validation rows (up to 300 per label): precision 0.9989, recall 0.9732, benign false positives 3.0%.
- Re-analysis with the random forest changed 0 of 137 predictions. All 10 report kinds worked in both formats.

**Load test** with 100,000 generated flows: the engine took 32 s and at most 440 MB for 27,512 alerts. A second pass added none. Topology took
0.2 s (0.9 s for suspicious flows only), the overview 0.2 s and the timeline 0.07 s.

## Known limitations

- **Live capture from a real interface was never tested**, because Npcap is not installed here. Live detection was tested with generated packets.
- The limits of the built-in checks were chosen by judgement, not tuned on real traffic. Slow scans below them are not found.
- Behaviour checks and window rules were measured on generated traffic only. No labelled capture is available.
- Flow rules cannot see payload. Encrypted or application-level attacks need the model.
- A flow is scored after it ends, so alerts of long connections come late.
- Hosts are not joined across captures.
- Reports and rule tests run inside the request. Large ones can take seconds.
- One job runs at a time. Validation and re-analysis wait behind a running training job.
- The limitations of the models are in [PHASE_2_HANDOVER.md](PHASE_2_HANDOVER.md#known-limitations).

## Requirements for the frontend

1. **Origin.** Allowed origins are ports 3000 and 8501 on localhost and 127.0.0.1. For another port, such as 5173 of Vite, change
   `TP_CORS_ORIGINS` in `.env`.
2. **Errors.** Every error is `{"error": {code, message, details, request_id}}`. Show `message` and decide by `code`.
3. **Jobs.** Uploads, training, validation, re-analysis, dataset inference and replays return a job id. Poll `GET /jobs/{id}` until `completed`,
   `failed` or `cancelled`.
4. **Live updates.** Use the WebSocket `/monitoring/sessions/{id}/updates?after=<flow id>`. Everything else is polled.
5. **Availability.** Ask `GET /monitoring/availability` before offering live capture and show its `problems`. A live start needs an explicit
   confirmation, sent as `authorised: true`.
6. **Order.** Stored JSON objects have no key order. Sort distributions by value.
7. **Times.** All are UTC. Send time parameters with an offset.
8. **Keep apart:** predicted class and confidence, anomaly score, rule measurements, analyst findings. Never show an anomaly score as a percentage.
   Show a confidence as the model's confidence, not as the probability of an attack.
9. **Wording.** Say "predicted" or "detected", not "confirmed attack", unless a finding has the verdict `confirmed_malicious`. Show `caution`,
   `note` and `limitations` texts.
10. **Missing data.** `null` means unknown or not measured, never 0. Reasons are in fields such as `not_scored_reason`.
11. **Replays and tests** must be visibly separate from operational data.
12. **Destructive actions** need a confirmation. Retention needs the preview and its code.
13. Do not add a login, a system health page or AI features.
