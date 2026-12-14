# API examples

**Added after the recording:** flows in `GET /flows`, `GET /hosts/{id}` and `POST /hunting/search` also have `predicted`, `confidence` and `is_anomaly` (each `null`
if the flow was not scored), and titles of window alerts read "Many ports: from 10.0.0.1 to 10.0.0.2 port 22". [API_REFERENCE.md](API_REFERENCE.md) is always current.

Recorded on 2026-12-14 from the running server with the active models and generated traffic. The traffic, rules and cases were test data and have been removed, so the ids no longer exist.
Lists are cut after one entry. Paths are below `/api/v1`. The order of keys inside stored JSON objects means nothing; sort distributions by value before showing them.

## POST /rules/tests

Body:

```json
{
 "candidates": [
  {
   "rule_id": "ae4fb56c-fdf4-4dd5-9a40-e154b081b598",
   "thresholds": [
    15,
    30
   ]
  }
 ],
 "selection": {
  "capture_ids": [
   "a359b6f4-952f-460a-8365-689d1d01e1ee"
  ]
 }
}
```

Answer:

```json
{
 "id": "45e85aa3-dabd-4082-afa1-1306642e4ab5",
 "origin": "rule_test",
 "status": "completed",
 "creates_alerts": false,
 "capture_id": null,
 "session_id": null,
 "inference_run_id": null,
 "summary": {
  "flows": 159,
  "comparison": [
   {
    "baseline": "E2E SSH attempts v1, count gte 15",
    "candidate": "E2E SSH attempts v1, count gte 30",
    "flows_in_both": 0,
    "only_baseline": 20,
    "only_candidate": 0,
    "only_baseline_flow_ids": [
     455,
     "... 19 more"
    ],
    "only_candidate_flow_ids": []
   }
  ]
 },
 "error_message": null,
 "created_at": "2026-12-14T06:41:38.336539Z",
 "completed_at": "2026-12-14T06:41:38.337648Z",
 "configuration": {
  "selection": {
   "time_to": null,
   "time_from": null,
   "capture_ids": [
    "a359b6f4-952f-460a-8365-689d1d01e1ee"
   ],
   "session_ids": []
  },
  "candidates": [
   {
    "label": "E2E SSH attempts v1, count gte 15",
    "definition": {
     "kind": "window",
     "filter": {
      "op": "eq",
      "field": "dst_port",
      "value": 22
     },
     "group_by": [
      "src_ip",
      "... 1 more"
     ],
     "conditions": [
      {
       "op": "gte",
       "field": null,
       "value": 15.0,
       "metric": "count"
      }
     ],
     "step_seconds": null,
     "window_seconds": 60
    },
    "rule_version_id": "5cf5e5ea-effb-47a4-9484-9486a653392a"
   },
   "... 1 more"
  ]
 },
 "executions": [
  {
   "id": 9,
   "run_id": "45e85aa3-dabd-4082-afa1-1306642e4ab5",
   "rule_version_id": "5cf5e5ea-effb-47a4-9484-9486a653392a",
   "flows_evaluated": 159,
   "matches": 1,
   "undetermined": 1,
   "seconds": 0.0061,
   "result": {
    "matches": 1,
    "seconds": 0.0061,
    "examples": [
     {
      "flows": 20,
      "group": {
       "dst_ip": "198.51.100.5",
       "src_ip": "192.0.2.66"
      },
      "context": "a359b6f4-952f-460a-8365-689d1d01e1ee",
      "flow_ids": [
       455,
       "... 19 more"
      ],
      "measured": [
       {
        "op": "gte",
        "value": 20,
        "metric": "count",
        "threshold": 15.0
       }
      ],
      "window_start": "2023-11-14T22:15:00+00:00",
      "window_seconds": 60
     }
    ],
    "modified": true,
    "candidate": "E2E SSH attempts v1, count gte 15",
    "undetermined": 1,
    "examples_shown": 1,
    "flows_involved": 20,
    "flows_evaluated": 159
   },
   "created_at": "2026-12-14T06:41:38.337648Z"
  },
  "... 1 more"
 ]
}
```

## GET /rules/fields

```json
{
 "fields": [
  {
   "field": "protocol",
   "type": "text",
   "operators": [
    "eq",
    "... 5 more"
   ],
   "description": "TCP, UDP, ICMP and so on"
  },
  "... 58 more"
 ],
 "operators": {
  "eq": "equals",
  "ne": "differs",
  "gt": "greater than",
  "gte": "at least",
  "lt": "less than",
  "lte": "at most",
  "between": "a list of two limits, both included",
  "in": "one of a list",
  "not_in": "none of a list",
  "contains": "contains the text, ignoring case",
  "in_subnet": "inside a network such as 10.0.0.0/8",
  "not_in_subnet": "outside a network",
  "is_missing": "the value is not available",
  "is_present": "the value is available"
 },
 "window": {
  "max_overlap": 12,
  "group_by": [
   "host",
   "... 5 more"
  ],
  "distinct_fields": [
   "src_ip",
   "... 4 more"
  ]
 },
 "limits": {
  "depth": 5,
  "conditions": 50,
  "list_values": 500,
  "test_flows": 200000
 },
 "transitions": {
  "draft": [
   "archived",
   "... 1 more"
  ],
  "enabled": [
   "archived",
   "... 1 more"
  ],
  "disabled": [
   "archived",
   "... 1 more"
  ],
  "archived": [
   "disabled"
  ]
 },
 "missing_values": "A comparison with an unavailable value is undetermined. It never matches and is counted separately.",
 "examples": {
  "flow": {
   "kind": "flow",
   "match": {
    "all": [
     {
      "field": "protocol",
      "op": "eq",
      "value": "TCP"
     },
     "... 1 more"
    ]
   }
  },
  "window": {
   "kind": "window",
   "filter": {
    "field": "dst_port",
    "op": "eq",
    "value": 22
   },
   "group_by": [
    "src_ip",
    "... 1 more"
   ],
   "window_seconds": 60,
   "step_seconds": null,
   "conditions": [
    {
     "metric": "count",
     "op": "gte",
     "value": 20
    }
   ]
  }
 }
}
```

## GET /detections/policy

```json
{
 "version": "1",
 "meaning": "Severity is the suggested urgency of a review. It is not a probability of an attack.",
 "severities": [
  "info",
  "... 4 more"
 ],
 "sources": {
  "model": "Rated by predicted class, one level lower below 70% confidence.",
  "anomaly": "Always low: unusual traffic is not necessarily malicious. The score is kept separately.",
  "flow_rule": "The severity that the rule's author chose.",
  "window_rule": "The severity that the rule's author chose.",
  "behaviour": "Fixed per built-in check. These are heuristics, not attack signatures.",
  "statistic": "Always info. Statistics describe traffic and never create alerts.",
  "analyst_finding": "Set by the analyst in an investigation or incident. Detectors never create findings."
 },
 "model_classes": {
  "DDoS": "high",
  "DoS": "high",
  "Botnet": "high",
  "Infiltration": "high",
  "Webattack": "medium",
  "Bruteforce": "medium",
  "Portscan": "low",
  "other attack classes": "medium"
 },
 "alerts": {
  "created_for": "Every detection above info in an original capture analysis or a live session.",
  "not_created_for": "Replays, rule tests and validation runs. They are repeated or experimental processing."
 },
 "grouping": {
  "same": [
   "capture or live session",
   "... 4 more"
  ],
  "maximum_gap_seconds": 900,
  "note": "Alerts stay individual records. A shared attack class alone never joins alerts of different hosts."
 },
 "builtin_checks": [
  {
   "name": "port-fan-out",
   "version": 1,
   "source": "behaviour",
   "title": "One host contacted many ports of another",
   "description": "At least 30 different destination ports between two hosts within 60 seconds.",
   "severity": "medium",
   "definition": {
    "kind": "window",
    "filter": null,
    "group_by": [
     "src_ip",
     "... 1 more"
    ],
    "window_seconds": 60,
    "step_seconds": null,
    "conditions": [
     {
      "metric": "distinct",
      "field": "dst_port",
      "op": "gte",
      "value": 30.0
     }
    ]
   }
  },
  "... 4 more"
 ]
}
```

## GET /detections/{id}

```json
{
 "detection": {
  "id": 10,
  "source": "window_rule",
  "detection_type": "E2E SSH attempts",
  "title": "E2E SSH attempts (src_ip 192.0.2.66, dst_ip 198.51.100.5)",
  "severity": "medium",
  "severity_basis": "Chosen in version 1 of the rule.",
  "confidence": null,
  "score": 20.0,
  "threshold": 15.0,
  "model_version_id": null,
  "rule_version_id": "5cf5e5ea-effb-47a4-9484-9486a653392a",
  "builtin": null,
  "origin": "capture",
  "run_id": "bfe1948f-634f-45a4-93a6-7ee78465d004",
  "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
  "session_id": null,
  "flow_id": null,
  "prediction_id": null,
  "anomaly_id": null,
  "src_ip": "192.0.2.66",
  "dst_ip": "198.51.100.5",
  "dst_port": null,
  "protocol": null,
  "occurred_at": "2023-11-14T22:15:21Z",
  "ended_at": "2023-11-14T22:15:59.050000Z",
  "created_at": "2026-12-14T06:41:16.552390Z",
  "evidence": {
   "rule": "E2E SSH attempts",
   "flows": 20,
   "group": {
    "dst_ip": "198.51.100.5",
    "src_ip": "192.0.2.66"
   },
   "measured": [
    {
     "op": "gte",
     "value": 20,
     "metric": "count",
     "threshold": 15.0
    }
   ],
   "flows_linked": 20,
   "rule_version": 1,
   "window_start": "2023-11-14T22:15:00+00:00",
   "window_seconds": 60
  }
 },
 "model": null,
 "rule": {
  "rule_id": "ae4fb56c-fdf4-4dd5-9a40-e154b081b598",
  "name": "E2E SSH attempts",
  "version": 1,
  "content_hash": "a2b2761d1bfb86f1c78f41dee5be85fc8322edb135adb1a2e2edd7f352bf8438",
  "definition": {
   "kind": "window",
   "filter": {
    "op": "eq",
    "field": "dst_port",
    "value": 22
   },
   "group_by": [
    "src_ip",
    "... 1 more"
   ],
   "conditions": [
    {
     "op": "gte",
     "field": null,
     "value": 15.0,
     "metric": "count"
    }
   ],
   "step_seconds": null,
   "window_seconds": 60
  }
 },
 "flows": [
  {
   "id": 455,
   "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
   "session_id": null,
   "src_ip": "192.0.2.66",
   "dst_ip": "198.51.100.5",
   "src_port": 45000,
   "dst_port": 22,
   "protocol": "TCP",
   "started_at": "2023-11-14T22:15:21Z",
   "ended_at": "2023-11-14T22:15:21.050000Z",
   "duration_us": 50000,
   "fwd_packets": 4,
   "bwd_packets": 2,
   "fwd_bytes": 300,
   "bwd_bytes": 800,
   "wire_bytes": 1448,
   "termination": "fin",
   "complete": true,
   "not_scored_reason": null
  },
  "... 19 more"
 ],
 "alert_id": "6bbf9285-61d8-48e7-996c-e382e575b7ee"
}
```

## GET /detections/runs

Query: `{"capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee"}`

```json
{
 "items": [
  {
   "id": "60a27479-4128-4953-be1f-71c30cb86ad6",
   "origin": "replay",
   "status": "completed",
   "creates_alerts": false,
   "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
   "session_id": "fbfb85ee-3457-479d-a8ee-c09d6b13857d",
   "inference_run_id": "200619e4-2511-441e-b4a4-d117e6ab7462",
   "summary": {
    "detections": {
     "behaviour": 2,
     "flow_rule": 1,
     "window_rule": 1
    },
    "new_alerts": 0,
    "severities": {
     "low": 2,
     "medium": 2
    },
    "engine_seconds": 0.0726
   },
   "error_message": null,
   "created_at": "2026-12-14T06:41:26.230466Z",
   "completed_at": "2026-12-14T06:41:26.600800Z"
  },
  "... 1 more"
 ],
 "total": 2,
 "page": 1,
 "page_size": 25,
 "pages": 1
}
```

## GET /alert-groups/{id}

```json
{
 "id": "510b823a-17ed-4ff1-80be-88abd6eb286e",
 "title": "E2E SSH attempts: 192.0.2.66 to 198.51.100.5",
 "source": "window_rule",
 "detection_type": "E2E SSH attempts",
 "severity": "medium",
 "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
 "session_id": null,
 "src_ip": "192.0.2.66",
 "dst_ip": "198.51.100.5",
 "first_occurrence": "2023-11-14T22:15:21Z",
 "last_occurrence": "2023-11-14T22:15:21Z",
 "alert_count": 1,
 "created_at": "2026-12-14T06:41:16.584339Z",
 "alerts_by_status": {
  "investigating": 1
 },
 "related_groups": [
  {
   "id": "8d41e863-a4d7-47be-9259-c509c583c323",
   "title": "port-fan-out: 192.0.2.66 to 198.51.100.5",
   "source": "behaviour",
   "detection_type": "port-fan-out",
   "severity": "medium",
   "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
   "session_id": null,
   "src_ip": "192.0.2.66",
   "dst_ip": "198.51.100.5",
   "first_occurrence": "2023-11-14T22:14:20Z",
   "last_occurrence": "2023-11-14T22:14:20Z",
   "alert_count": 1,
   "created_at": "2026-12-14T06:41:16.584339Z"
  },
  "... 1 more"
 ]
}
```

## GET /hosts/{id}

```json
{
 "id": 7,
 "ip": "192.0.2.66",
 "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
 "session_id": null,
 "first_seen": "2023-11-14T22:14:20Z",
 "last_seen": "2023-11-14T22:15:59.060000Z",
 "flows_as_source": 120,
 "flows_as_destination": 20,
 "wire_bytes": 42160,
 "protocols": {
  "TCP": 140
 },
 "observations": [
  {
   "kind": "mac",
   "value": "02:00:00:00:00:01",
   "source": "ethernet",
   "first_seen": "2023-11-14T22:14:20Z",
   "last_seen": "2023-11-14T22:15:59.050000Z",
   "count": 180
  }
 ],
 "related": {
  "detections_by_source": {
   "behaviour": 1,
   "flow_rule": 1,
   "window_rule": 1
  },
  "alerts_by_status": {
   "investigating": 2,
   "new": 1
  },
  "addresses_sharing_mac": {
   "02:00:00:00:00:01": 5
  },
  "mac_note": "A MAC address shared by several addresses usually belongs to a router, not to this host.",
  "answered_ports": [],
  "answered_ports_note": "Ports on which this address sent packets back. The services behind them are not identified.",
  "same_address_in_other_contexts": [],
  "case_ids": [],
  "alert_groups": 3
 }
}
```

## GET /topology

Query: `{"capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee"}`

```json
{
 "elements": {
  "nodes": [
   {
    "data": {
     "id": "192.0.2.10",
     "label": "192.0.2.10",
     "host_id": 6,
     "hostnames": [],
     "mac_addresses": [
      "02:00:00:00:00:01"
     ],
     "flows": 19,
     "wire_bytes": 6428,
     "detections": 1,
     "highest_severity": "low"
    }
   },
   "... 4 more"
  ],
  "edges": [
   {
    "data": {
     "id": "192.0.2.66->198.51.100.5",
     "source": "192.0.2.66",
     "target": "198.51.100.5",
     "flows": 120,
     "packets": 320,
     "wire_bytes": 40960,
     "protocols": [
      "TCP"
     ],
     "first_seen": "2023-11-14T22:14:20Z",
     "last_seen": "2023-11-14T22:15:59.050000Z",
     "detections": 3,
     "suspicious_flows": 120,
     "highest_severity": "medium",
     "sample_flow_ids": [
      455,
      "... 4 more"
     ]
    }
   },
   "... 3 more"
  ]
 },
 "total_edges": 4,
 "shown_edges": 4,
 "truncated": false,
 "context": {
  "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
  "session_id": null
 },
 "centre": null,
 "depth": null,
 "note": "Nodes are addresses observed in this capture or session. Node totals cover the shown edges only. The arrow points from the sender of the first packet."
}
```

## GET /hunting/fields

```json
{
 "entities": {
  "flows": {
   "fields": [
    {
     "field": "protocol",
     "type": "text",
     "operators": [
      "eq",
      "... 5 more"
     ],
     "description": "TCP, UDP, ICMP and so on"
    },
    "... 72 more"
   ],
   "sort": [
    "started_at",
    "... 3 more"
   ]
  },
  "detections": {
   "fields": [
    {
     "field": "source",
     "type": "text",
     "operators": [
      "eq",
      "... 5 more"
     ],
     "description": "model, anomaly, flow_rule, window_rule, behaviour or statistic"
    },
    "... 17 more"
   ],
   "sort": [
    "occurred_at",
    "... 3 more"
   ]
  },
  "hosts": {
   "fields": [
    {
     "field": "ip",
     "type": "ip",
     "operators": [
      "eq",
      "... 7 more"
     ],
     "description": "Address"
    },
    "... 12 more"
   ],
   "sort": [
    "last_seen",
    "... 3 more"
   ]
  },
  "alerts": {
   "fields": [
    {
     "field": "source",
     "type": "text",
     "operators": [
      "eq",
      "... 5 more"
     ],
     "description": "model, anomaly, flow_rule, window_rule, behaviour or statistic"
    },
    "... 20 more"
   ],
   "sort": [
    "occurred_at",
    "... 2 more"
   ]
  }
 },
 "operators": {
  "eq": "equals",
  "ne": "differs",
  "gt": "greater than",
  "gte": "at least",
  "lt": "less than",
  "lte": "at most",
  "between": "a list of two limits, both included",
  "in": "one of a list",
  "not_in": "none of a list",
  "contains": "contains the text, ignoring case",
  "in_subnet": "inside a network such as 10.0.0.0/8",
  "not_in_subnet": "outside a network",
  "is_missing": "the value is not available",
  "is_present": "the value is available"
 },
 "max_export": 50000
}
```

## POST /hunting/search

Body:

```json
{
 "query": {
  "entity": "flows",
  "where": {
   "all": [
    {
     "field": "dst_port",
     "op": "eq",
     "value": 22
    },
    {
     "field": "bwd_packets",
     "op": "gte",
     "value": 1
    }
   ]
  }
 },
 "page_size": 1
}
```

Answer:

```json
{
 "items": [
  {
   "id": 478,
   "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
   "session_id": null,
   "src_ip": "192.0.2.66",
   "dst_ip": "198.51.100.5",
   "src_port": 45019,
   "dst_port": 22,
   "protocol": "TCP",
   "started_at": "2023-11-14T22:15:59Z",
   "ended_at": "2023-11-14T22:15:59.050000Z",
   "duration_us": 50000,
   "fwd_packets": 4,
   "bwd_packets": 2,
   "fwd_bytes": 300,
   "bwd_bytes": 800,
   "wire_bytes": 1448,
   "termination": "fin",
   "complete": true,
   "not_scored_reason": null
  }
 ],
 "total": 21,
 "page": 1,
 "page_size": 1,
 "pages": 21,
 "entity": "flows",
 "milliseconds": 2.87
}
```

## GET /hunting/connections/alert/{id}

Query: `{"limit": 2}`

```json
{
 "start": {
  "kind": "alert",
  "id": "6bbf9285-61d8-48e7-996c-e382e575b7ee"
 },
 "elements": {
  "nodes": [
   {
    "data": {
     "id": "host:7",
     "kind": "host",
     "record_id": "7",
     "label": "192.0.2.66",
     "first_seen": "2023-11-14T22:14:20Z",
     "last_seen": "2023-11-14T22:15:59.060000Z"
    }
   },
   "... 8 more"
  ],
  "edges": [
   {
    "data": {
     "id": "host:7-flow:455-source of",
     "source": "host:7",
     "target": "flow:455",
     "label": "source of"
    }
   },
   "... 9 more"
  ]
 },
 "limit_per_kind": 2,
 "truncated": [
  "flows"
 ]
}
```

## GET /timeline

Query: `{"case_id": "c910bbdd-1972-4a32-87e2-d1caca6e1040", "order": "asc"}`

```json
{
 "items": [
  {
   "category": "behaviour_observation",
   "action": "detected",
   "title": "One host contacted many ports of another (src_ip 192.0.2.66, dst_ip 198.51.100.5)",
   "severity": "medium",
   "occurred_at": "2023-11-14T22:14:20Z",
   "recorded_at": "2026-12-14T06:41:16.552390Z",
   "record_id": "11",
   "case_id": null,
   "alert_id": null,
   "detection_id": 11,
   "origin": "capture",
   "case_reference": null,
   "time_meaning": "network traffic"
  },
  "... 13 more"
 ],
 "total": 14,
 "page": 1,
 "page_size": 50,
 "pages": 1
}
```

## GET /investigations/{id}

```json
{
 "id": "6da3afd8-c3d4-490c-88ef-771de1fc8584",
 "reference": "INV-0001",
 "kind": "investigation",
 "title": "E2E scan and SSH attempts",
 "description": "",
 "severity": "high",
 "status": "open",
 "owner": null,
 "resolution": null,
 "created_at": "2026-12-14T06:41:16.802495Z",
 "updated_at": "2026-12-14T06:41:16.877568Z",
 "resolved_at": null,
 "allowed_statuses": [
  "in_progress",
  "... 1 more"
 ],
 "notes": [
  {
   "id": 2,
   "text": "Test of the complete workflow.",
   "created_at": "2026-12-14T06:41:16.877568Z"
  }
 ],
 "findings": [
  {
   "id": 2,
   "title": "Generated scan",
   "description": "Generated test traffic.",
   "severity": "info",
   "verdict": "benign",
   "created_at": "2026-12-14T06:41:16.866016Z"
  }
 ],
 "links": [
  {
   "id": 4,
   "kind": "alert",
   "alert_id": "6bbf9285-61d8-48e7-996c-e382e575b7ee",
   "flow_id": null,
   "host_id": null,
   "investigation_id": null,
   "snapshot": {
    "id": "6bbf9285-61d8-48e7-996c-e382e575b7ee",
    "title": "E2E SSH attempts (src_ip 192.0.2.66, dst_ip 198.51.100.5)",
    "dst_ip": "198.51.100.5",
    "source": "window_rule",
    "src_ip": "192.0.2.66",
    "severity": "medium",
    "occurred_at": "2023-11-14T22:15:21+00:00"
   },
   "created_at": "2026-12-14T06:41:16.829453Z"
  },
  "... 1 more"
 ],
 "evidence": [],
 "incidents": [
  {
   "id": "c910bbdd-1972-4a32-87e2-d1caca6e1040",
   "reference": "INC-0002",
   "kind": "incident",
   "title": "E2E incident",
   "description": "",
   "severity": "medium",
   "status": "open",
   "owner": null,
   "resolution": null,
   "created_at": "2026-12-14T06:41:16.883605Z",
   "updated_at": "2026-12-14T06:41:16.899371Z",
   "resolved_at": null
  }
 ]
}
```

## GET /analytics/overview

```json
{
 "generated_at": "2026-12-14T06:41:35.931667Z",
 "window": {
  "time_from": null,
  "time_to": null,
  "origin": null,
  "capture_id": null,
  "session_id": null
 },
 "counting_rules": "Operational numbers cover the original analysis of each capture and live sessions. Replays, re-analyses, rule tests and validation runs are not added to them, and a flow counts once however many detectors reported it.",
 "traffic": {
  "flows": 159,
  "wire_bytes": 48588,
  "packets": 383,
  "not_scored": 22,
  "by_origin": {
   "capture": {
    "flows": 159,
    "wire_bytes": 48588,
    "packets": 383,
    "not_scored": 22
   }
  },
  "source": "packet captures and live monitoring",
  "stored_captures": 1
 },
 "predictions": {
  "scored_flows": 137,
  "predicted_normal": 137,
  "predicted_malicious": 0,
  "classes": {
   "Benign": 137
  },
  "note": "Model predictions, not confirmed attacks."
 },
 "anomalies": {
  "scored": 137,
  "flagged": 0
 },
 "suspicious_flows": 135,
 "detections_by_source": {
  "window_rule": 1,
  "flow_rule": 1,
  "behaviour": 2
 },
 "alerts": {
  "total": 4,
  "by_status": {
   "investigating": 2,
   "new": 2
  },
  "by_severity": {
   "medium": 2,
   "low": 2
  },
  "groups": 4,
  "recent": [
   {
    "id": "6bbf9285-61d8-48e7-996c-e382e575b7ee",
    "group_id": "510b823a-17ed-4ff1-80be-88abd6eb286e",
    "title": "E2E SSH attempts (src_ip 192.0.2.66, dst_ip 198.51.100.5)",
    "description": "The flows in this time window reach the limits of a detection rule. Chosen in version 1 of the rule.",
    "severity": "medium",
    "status": "investigating",
    "occurred_at": "2023-11-14T22:15:21Z",
    "resolution_note": null,
    "created_at": "2026-12-14T06:41:16.584339Z",
    "updated_at": "2026-12-14T06:41:16.830622Z",
    "detection": {
     "id": 10,
     "source": "window_rule",
     "detection_type": "E2E SSH attempts",
     "title": "E2E SSH attempts (src_ip 192.0.2.66, dst_ip 198.51.100.5)",
     "severity": "medium",
     "severity_basis": "Chosen in version 1 of the rule.",
     "confidence": null,
     "score": 20.0,
     "threshold": 15.0,
     "model_version_id": null,
     "rule_version_id": "5cf5e5ea-effb-47a4-9484-9486a653392a",
     "builtin": null,
     "origin": "capture",
     "run_id": "bfe1948f-634f-45a4-93a6-7ee78465d004",
     "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
     "session_id": null,
     "flow_id": null,
     "prediction_id": null,
     "anomaly_id": null,
     "src_ip": "192.0.2.66",
     "dst_ip": "198.51.100.5",
     "dst_port": null,
     "protocol": null,
     "occurred_at": "2023-11-14T22:15:21Z",
     "ended_at": "2023-11-14T22:15:59.050000Z",
     "created_at": "2026-12-14T06:41:16.552390Z",
     "evidence": {
      "rule": "E2E SSH attempts",
      "flows": 20,
      "group": {
       "dst_ip": "198.51.100.5",
       "src_ip": "192.0.2.66"
      },
      "measured": [
       {
        "op": "gte",
        "value": 20,
        "metric": "count",
        "threshold": 15.0
       }
      ],
      "flows_linked": 20,
      "rule_version": 1,
      "window_start": "2023-11-14T22:15:00+00:00",
      "window_seconds": 60
     }
    }
   },
   "... 3 more"
  ]
 },
 "investigations": {
  "open": 1,
  "by_status": {
   "open": 1
  }
 },
 "incidents": {
  "open": 1,
  "by_status": {
   "open": 1
  }
 },
 "monitoring": {
  "live": false,
  "session_id": null,
  "interface": null,
  "last_live_session_at": null
 },
 "datasets": {
  "files": 0,
  "rows": 0,
  "predicted_classes": {},
  "source": "uploaded or registered datasets",
  "note": "By processing time. Only the latest completed run of each file counts. Dataset rows have no addresses."
 },
 "models": [
  {
   "slot": "capture-anomaly",
   "model_version_id": "89579637-0d44-4028-808b-7983a58198b9",
   "name": "isolation-forest-capture",
   "version": 1,
   "evaluations": {
    "validation": {
     "benign_false_positive_rate": 0.01,
     "attack_detection_rate": 0.109539,
     "roc_auc": 0.875887
    },
    "test": {
     "benign_false_positive_rate": 0.008266,
     "attack_detection_rate": 0.117785,
     "roc_auc": 0.879748
    }
   }
  },
  "... 3 more"
 ],
 "validations": [
  {
   "id": "a08c3882-a075-4032-9d3c-b97eb4e75bfa",
   "name": "E2E rule on rows",
   "kind": "rules",
   "evaluation_type": "offline_labelled_dataset",
   "completed_at": "2026-12-14T06:41:29.994796Z",
   "candidates": [
    {
     "candidate": "many packets",
     "attack_detection": {
      "f1": 0.039131,
      "recall": 0.019968,
      "records": 8463,
      "precision": 0.970238,
      "true_negatives": 295,
      "true_positives": 163,
      "false_negatives": 8000,
      "false_positives": 5,
      "false_positive_rate": 0.016667
     }
    },
    "... 1 more"
   ]
  },
  "... 2 more"
 ]
}
```

## GET /analytics/trends

Query: `{"interval": "hour"}`

```json
{
 "interval": "hour",
 "window": {
  "time_from": null,
  "time_to": null,
  "origin": null,
  "capture_id": null,
  "session_id": null
 },
 "counting_rules": "Operational numbers cover the original analysis of each capture and live sessions. Replays, re-analyses, rule tests and validation runs are not added to them, and a flow counts once however many detectors reported it.",
 "traffic": [
  {
   "at": "2023-11-14T22:00:00Z",
   "flows": 159,
   "wire_bytes": 48588,
   "packets": 383
  }
 ],
 "predictions": [
  {
   "at": "2023-11-14T22:00:00Z",
   "class": "Benign",
   "flows": 137
  }
 ],
 "anomalies": [
  {
   "at": "2023-11-14T22:00:00Z",
   "scored": 137,
   "flagged": 0
  }
 ],
 "detections": [
  {
   "at": "2023-11-14T22:00:00Z",
   "source": "behaviour",
   "severity": "low",
   "count": 1
  },
  "... 3 more"
 ],
 "alerts": [
  {
   "at": "2023-11-14T22:00:00Z",
   "severity": "low",
   "count": 2
  },
  "... 1 more"
 ]
}
```

## GET /analytics/detections

```json
{
 "window": {
  "time_from": null,
  "time_to": null,
  "origin": null,
  "capture_id": null,
  "session_id": null
 },
 "counting_rules": "Operational numbers cover the original analysis of each capture and live sessions. Replays, re-analyses, rule tests and validation runs are not added to them, and a flow counts once however many detectors reported it.",
 "frequency": [
  {
   "source": "window_rule",
   "detection_type": "E2E SSH attempts",
   "severity": "medium",
   "count": 1,
   "first": "2023-11-14T22:15:21Z",
   "last": "2023-11-14T22:15:21Z"
  },
  "... 3 more"
 ],
 "alert_status_by_source": {
  "flow_rule": {
   "new": 1
  },
  "behaviour": {
   "new": 1,
   "investigating": 1
  },
  "window_rule": {
   "investigating": 1
  }
 },
 "top_sources": [
  {
   "address": "192.0.2.66",
   "alerts": 3
  },
  "... 1 more"
 ],
 "top_destinations": [
  {
   "address": "198.51.100.5",
   "alerts": 3
  },
  "... 1 more"
 ],
 "largest_groups": [
  {
   "id": "510b823a-17ed-4ff1-80be-88abd6eb286e",
   "title": "E2E SSH attempts: 192.0.2.66 to 198.51.100.5",
   "severity": "medium",
   "alerts": 1,
   "first_occurrence": "2023-11-14T22:15:21Z",
   "last_occurrence": "2023-11-14T22:15:21Z"
  },
  "... 3 more"
 ]
}
```

## GET /analytics/cases

```json
{
 "investigations": {
  "total": 1,
  "by_status": {
   "open": 1
  },
  "by_severity": {
   "high": 1
  },
  "mean_hours_to_resolve": null
 },
 "incidents": {
  "total": 1,
  "by_status": {
   "open": 1
  },
  "by_severity": {
   "medium": 1
  },
  "mean_hours_to_resolve": null
 }
}
```

## GET /analytics/models

```json
{
 "window": {
  "time_from": null,
  "time_to": null,
  "origin": null,
  "capture_id": null,
  "session_id": null
 },
 "operational": [
  {
   "model_version_id": "876875b9-3a84-49c3-ad45-cb0d755398dc",
   "name": "lightgbm-class-capture",
   "version": 1,
   "flows": 137,
   "mean_confidence": 0.765326,
   "predicted_malicious": 0,
   "low_confidence": 100,
   "analyst_verdicts": {}
  }
 ],
 "note": "Operational traffic has no ground truth, so these numbers are not accuracy. Labelled results are in the validation statistics and in the model registry."
}
```

## GET /analytics/validations

Query: `{"limit": 1}`

```json
{
 "note": "Offline evaluations. They are separate from operational traffic.",
 "runs": [
  {
   "id": "a08c3882-a075-4032-9d3c-b97eb4e75bfa",
   "name": "E2E rule on rows",
   "kind": "rules",
   "evaluation_type": "offline_labelled_dataset",
   "completed_at": "2026-12-14T06:41:29.994796Z",
   "candidates": [
    {
     "candidate": "many packets",
     "attack_detection": {
      "f1": 0.039131,
      "recall": 0.019968,
      "records": 8463,
      "precision": 0.970238,
      "true_negatives": 295,
      "true_positives": 163,
      "false_negatives": 8000,
      "false_positives": 5,
      "false_positive_rate": 0.016667
     }
    },
    "... 1 more"
   ]
  }
 ]
}
```

## GET /validation-runs/{id} (dataset)

```json
{
 "id": "1bf822bf-8134-4a49-bd58-1747bc85a5f9",
 "name": "E2E validation rows",
 "kind": "dataset",
 "status": "completed",
 "error_message": null,
 "job_id": "0080a77d-98fd-4c24-b6bc-f717c61ac36e",
 "model_version_id": "6ee4b4fc-dbaa-461b-bfaf-9db208d52309",
 "split_id": "bc3030eb-ce91-403d-b71a-411db80873b5",
 "capture_id": null,
 "session_id": null,
 "created_at": "2026-12-14T06:41:17.116357Z",
 "started_at": "2026-12-14T06:41:19.316631Z",
 "completed_at": "2026-12-14T06:41:21.436453Z",
 "configuration": {
  "kind": "dataset",
  "name": "E2E validation rows",
  "selection": {
   "seed": 7,
   "labels": null,
   "subset": "validation",
   "classes": null,
   "include_benign": true,
   "rows_per_label": 300
  },
  "model_version_id": "6ee4b4fc-dbaa-461b-bfaf-9db208d52309"
 },
 "results": {
  "latency": {
   "note": "Measured in batches of 5,000 rows, without reading and storing.",
   "inference_seconds": 0.2989,
   "mean_ms_per_record": 0.03532
  },
  "selection": {
   "rows": 8463,
   "labels": {
    "DDoS": 300,
    "Benign": 300,
    "Botnet": 300,
    "DDoS-DNS": 300,
    "DDoS-NTP": 300,
    "DDoS-Syn": 300,
    "DDoS-UDP": 300,
    "DoS-Hulk": 300,
    "DoS-Rudy": 102,
    "Portscan": 300,
    "DDoS-HOIC": 300,
    "DDoS-LDAP": 300,
    "DDoS-SNMP": 300,
    "DDoS-TFTP": 300,
    "DDoS-MSSQL": 300,
    "DDoS-UDPLag": 300,
    "DDoS-Ddossim": 300,
    "DDoS-NetBIOS": 99,
    "DoS-Slowbody": 93,
    "DoS-Slowread": 300,
    "Infiltration": 300,
    "DoS-Goldeneye": 300,
    "DoS-Slowloris": 300,
    "Webattack-XSS": 129,
    "Bruteforce-FTP": 300,
    "Bruteforce-SSH": 300,
    "DDoS-LOIC-HTTP": 300,
    "DDoS-Slowloris": 276,
    "DoS-Heartbleed": 2,
    "Webattack-SQLi": 16,
    "DoS-Slowheaders": 246,
    "DoS-Slowhttptest": 300,
    "Webattack-bruteforce": 300
   },
   "first_source_rows": [
    13663,
    "... 19 more"
   ]
  },
  "candidates": [
   {
    "classes": {
     "accuracy": 0.965261,
     "macro_f1": 0.897826,
     "per_class": [
      {
       "f1": 0.718519,
       "fpr": 0.026828,
       "class": "Benign",
       "recall": 0.97,
       "support": 300,
       "reliable": true,
       "precision": 0.570588,
       "never_predicted": false
      },
      "... 7 more"
     ],
     "low_support": [],
     "weighted_f1": 0.965205,
     "macro_recall": 0.905604,
     "not_evaluated": [],
     "macro_precision": 0.923185,
     "confusion_matrix": {
      "classes": [
       "Benign",
       "... 7 more"
      ],
      "rows_true_columns_predicted": [
       [
        291,
        "... 7 more"
       ],
       "... 7 more"
      ]
     }
    },
    "outcomes": {
     "unlabelled": 0,
     "true_negative": 291,
     "true_positive": 7944,
     "false_negative": 219,
     "false_positive": 9
    },
    "candidate": "lightgbm-class-full v1",
    "per_label": [
     {
      "label": "Benign",
      "flagged": 9,
      "records": 300,
      "reliable": true,
      "flagged_rate": 0.03
     },
     "... 32 more"
    ],
    "attack_detection": {
     "f1": 0.985853,
     "recall": 0.973172,
     "records": 8463,
     "precision": 0.998868,
     "true_negatives": 291,
     "true_positives": 7944,
     "false_negatives": 219,
     "false_positives": 9,
     "false_positive_rate": 0.03
    },
    "model_version_id": "6ee4b4fc-dbaa-461b-bfaf-9db208d52309"
   }
  ],
  "kept_records": {
   "unlabelled": 100,
   "true_negative": 100,
   "true_positive": 100,
   "false_negative": 500,
   "false_positive": 500
  },
  "evaluation_type": "offline_labelled_dataset"
 },
 "limitations": [
  "The validation rows were used to choose hyperparameters and active models, so results are slightly optimistic.",
  "... 2 more"
 ]
}
```

## GET /validation-runs/{id} (replay)

```json
{
 "id": "d26c2ec2-3783-4f4b-8402-90e7643db37e",
 "name": "E2E replay",
 "kind": "replay",
 "status": "completed",
 "error_message": null,
 "job_id": "987bc849-cfcf-4ef1-8323-fb6be9b5c77c",
 "model_version_id": "876875b9-3a84-49c3-ad45-cb0d755398dc",
 "split_id": null,
 "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
 "session_id": "fbfb85ee-3457-479d-a8ee-c09d6b13857d",
 "created_at": "2026-12-14T06:41:21.684408Z",
 "started_at": "2026-12-14T06:41:24.633828Z",
 "completed_at": "2026-12-14T06:41:26.695075Z",
 "configuration": {
  "kind": "replay",
  "name": "E2E replay",
  "labels": [
   {
    "label": "Portscan",
    "match": {
     "all": [
      {
       "op": "eq",
       "field": "src_ip",
       "value": "192.0.2.66"
      },
      "... 1 more"
     ]
    }
   },
   "... 1 more"
  ],
  "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
  "model_version_id": null,
  "rule_version_ids": null,
  "unlabelled_is_benign": true
 },
 "results": {
  "flows": 159,
  "latency": {
   "packets": 383,
   "engine_seconds": 0.0726,
   "replay_seconds": 1.9386,
   "model_ms_per_flow": 0.16107,
   "packets_per_second": 197.6,
   "traffic_time_to_detection": {
    "median_seconds": 21.501,
    "maximum_seconds": 280.1
   }
  },
  "candidates": [
   {
    "outcomes": {
     "unlabelled": 0,
     "true_negative": 39,
     "true_positive": 100,
     "false_negative": 20,
     "false_positive": 0
    },
    "candidate": "behaviour: port-fan-out",
    "per_label": [
     {
      "label": "Benign",
      "flagged": 0,
      "records": 39,
      "reliable": true,
      "flagged_rate": 0.0
     },
     "... 2 more"
    ],
    "flagged_flows": 100,
    "attack_detection": {
     "f1": 0.909091,
     "recall": 0.833333,
     "records": 159,
     "precision": 1.0,
     "true_negatives": 39,
     "true_positives": 100,
     "false_negatives": 20,
     "false_positives": 0,
     "false_positive_rate": 0.0
    }
   },
   "... 4 more"
  ],
  "detections": {
   "detections": {
    "behaviour": 2,
    "flow_rule": 1,
    "window_rule": 1
   },
   "new_alerts": 0,
   "severities": {
    "low": 2,
    "medium": 2
   },
   "engine_seconds": 0.0726
  },
  "flows_sha256": "c44f311368d23fbd281986dda540c61d07da35e7024275ed6e9c882d82a7d4b1",
  "ground_truth": "given by the analyst",
  "kept_records": {
   "unlabelled": 100,
   "true_negative": 100,
   "true_positive": 100,
   "false_negative": 500,
   "false_positive": 500
  },
  "labelled_flows": 159,
  "evaluation_type": "offline_capture_replay",
  "detection_events": [
   {
    "id": 16,
    "title": "Contact at very regular intervals (src_ip 192.0.2.10, dst_ip 203.0.113.9, dst_port 443)",
    "source": "behaviour",
    "severity": "low",
    "occurred_at": "2023-11-14T22:13:20.500000+00:00"
   },
   "... 3 more"
  ],
  "detection_run_id": "60a27479-4128-4953-be1f-71c30cb86ad6"
 },
 "limitations": [
  "traffic_time_to_detection is capture time from the first packet to the end of the flow or window. A flow can only be scored after it ended.",
  "... 3 more"
 ]
}
```

## GET /validation-runs/{id} (rules)

```json
{
 "id": "a08c3882-a075-4032-9d3c-b97eb4e75bfa",
 "name": "E2E rule on rows",
 "kind": "rules",
 "status": "completed",
 "error_message": null,
 "job_id": "d4e88693-14b2-4f1f-978f-e76b2fb878eb",
 "model_version_id": null,
 "split_id": "bc3030eb-ce91-403d-b71a-411db80873b5",
 "capture_id": null,
 "session_id": null,
 "created_at": "2026-12-14T06:41:26.750129Z",
 "started_at": "2026-12-14T06:41:29.689256Z",
 "completed_at": "2026-12-14T06:41:29.994796Z",
 "configuration": {
  "kind": "rules",
  "name": "E2E rule on rows",
  "rows": {
   "seed": 7,
   "labels": null,
   "subset": "validation",
   "classes": null,
   "include_benign": true,
   "rows_per_label": 300
  },
  "flows": null,
  "labels": [],
  "candidates": [
   {
    "name": "many packets",
    "rule_id": null,
    "version": null,
    "definition": {
     "kind": "flow",
     "match": {
      "op": "gte",
      "field": "total_packets",
      "value": 100
     }
    },
    "thresholds": null
   },
   "... 1 more"
  ],
  "unlabelled_is_benign": false
 },
 "results": {
  "records": 8463,
  "candidates": [
   {
    "matches": 168,
    "seconds": 0.0059,
    "outcomes": {
     "unlabelled": 0,
     "true_negative": 295,
     "true_positive": 163,
     "false_negative": 8000,
     "false_positive": 5
    },
    "candidate": "many packets",
    "per_label": [
     {
      "label": "Benign",
      "flagged": 5,
      "records": 300,
      "reliable": true,
      "flagged_rate": 0.016667
     },
     "... 32 more"
    ],
    "definition": {
     "kind": "flow",
     "match": {
      "op": "gte",
      "field": "total_packets",
      "value": 100
     }
    },
    "undetermined": 0,
    "flows_involved": 168,
    "flows_evaluated": 8463,
    "rule_version_id": null,
    "attack_detection": {
     "f1": 0.039131,
     "recall": 0.019968,
     "records": 8463,
     "precision": 0.970238,
     "true_negatives": 295,
     "true_positives": 163,
     "false_negatives": 8000,
     "false_positives": 5,
     "false_positive_rate": 0.016667
    }
   },
   "... 1 more"
  ],
  "comparison": [
   {
    "baseline": "many packets",
    "candidate": "more packets",
    "flows_in_both": 3,
    "only_baseline": 165,
    "only_candidate": 0,
    "only_baseline_flow_ids": [
     44,
     "... 99 more"
    ],
    "only_candidate_flow_ids": []
   }
  ],
  "kept_records": {
   "unlabelled": 100,
   "true_negative": 100,
   "true_positive": 100,
   "false_negative": 500,
   "false_positive": 500
  },
  "evaluation_type": "offline_labelled_dataset"
 },
 "limitations": [
  "The validation rows were used to choose hyperparameters and active models, so results are slightly optimistic.",
  "... 3 more"
 ]
}
```

## GET /validation-runs/{id}/results

Query: `{"page_size": 1}`

```json
{
 "items": [
  {
   "id": 2960,
   "candidate": "behaviour: port-fan-out",
   "outcome": "false_negative",
   "correct_class": null,
   "truth": "Bruteforce",
   "predicted": "no match",
   "confidence": null,
   "source_row": null,
   "flow_id": 614,
   "details": {}
  }
 ],
 "total": 795,
 "page": 1,
 "page_size": 1,
 "pages": 795
}
```

## GET /historical-analyses/{id}

```json
{
 "id": "8886c411-5eb7-4637-8ff3-23edc29772f1",
 "name": "random-forest-class-capture v1 on e2e",
 "status": "completed",
 "error_message": null,
 "job_id": "bb0bc541-de82-4dfa-8963-9841203e67c6",
 "capture_id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
 "dataset_version_id": null,
 "source_sha256": "14bdd065ba64ce14863ce8f3682215496641b260f9fa5ab10c99cb0591fd7f56",
 "baseline_run_id": "b4d69430-8b7c-43a5-8da7-a65b59424a40",
 "run_id": "d092682e-82a1-4e32-a401-4676d605bd1f",
 "model_version_id": "26a6bad1-0fb1-405a-a850-b0237476c2d2",
 "feature_schema_id": "45741347-b748-4eb8-b1bc-80e7bb9ac3e8",
 "created_at": "2026-12-14T06:41:30.348419Z",
 "completed_at": "2026-12-14T06:41:35.463623Z",
 "preprocessing": {
  "features": [
   "Flow Duration",
   "... 35 more"
  ],
  "fitted_on": "training split only",
  "transform": "standard",
  "imputation": "median",
  "padding_harmonised": true,
  "phase1_config_hash": "9284434959ba779f29a718a4a6ac10bba859875aafe9eaa6d057d986aaa782b3"
 },
 "comparison": {
  "level": "model_classes",
  "notes": [
   "Without ground truth, a change shows a different opinion, not an improvement."
  ],
  "changed": 0,
  "baseline": {
   "name": "lightgbm-class-capture",
   "target": "class",
   "classes": [
    "Benign",
    "... 7 more"
   ],
   "version": 1,
   "artifact_sha256": "eb8060a9b1eaea92223c81c851629237ffa7c74c51dce9047ffa97fb6ead2d36",
   "model_version_id": "876875b9-3a84-49c3-ad45-cb0d755398dc",
   "feature_schema_id": "45741347-b748-4eb8-b1bc-80e7bb9ac3e8"
  },
  "agreement": 1.0,
  "candidate": {
   "name": "random-forest-class-capture",
   "target": "class",
   "classes": [
    "Benign",
    "... 7 more"
   ],
   "version": 1,
   "artifact_sha256": "2c1ab2eded17dbe57e164998e09436958ae7ed57f11cf1f98435e3f6d9ba619a",
   "model_version_id": "26a6bad1-0fb1-405a-a850-b0237476c2d2",
   "feature_schema_id": "45741347-b748-4eb8-b1bc-80e7bb9ac3e8"
  },
  "confidence": {
   "note": "For records with the same class in both runs. Each model has its own calibration.",
   "records": 137,
   "mean_change": 0.123642,
   "largest_change": 0.243798
  },
  "same_model": false,
  "transitions": [
   {
    "to": "Benign",
    "from": "Benign",
    "records": 137
   }
  ],
  "compared_records": 137,
  "same_feature_schema": true
 }
}
```

## GET /historical-analyses/{id}/changes

```json
{
 "total": 0,
 "offset": 0,
 "limit": 100,
 "rows": []
}
```

## GET /retention/usage

```json
{
 "areas": {
  "uploads": {
   "files": 0,
   "bytes": 0
  },
  "processed": {
   "files": 10,
   "bytes": 1144769
  },
  "splits": {
   "files": 5,
   "bytes": 77159829
  },
  "models": {
   "files": 27,
   "bytes": 463166675
  },
  "pcap": {
   "files": 1,
   "bytes": 54740
  },
  "evidence": {
   "files": 0,
   "bytes": 0
  },
  "reports": {
   "files": 0,
   "bytes": 0
  },
  "archive": {
   "files": 0,
   "bytes": 0
  },
  "logs": {
   "files": 119,
   "bytes": 165205
  },
  "tmp": {
   "files": 0,
   "bytes": 0
  }
 },
 "database_bytes": 41818655,
 "largest_tables": [
  {
   "table": "flows",
   "bytes": 20807680
  },
  "... 14 more"
 ],
 "disk_free_bytes": 10710323200,
 "disk_total_bytes": 274789822464
}
```

## GET /retention/policies

```json
{
 "policies": [
  {
   "category": "captures",
   "enabled": false,
   "keep_days": 90,
   "action": "archive",
   "updated_at": "2026-12-14T06:41:38.146859Z",
   "description": "Packet captures with their flows, predictions, detections, alerts, replays, validations and re-analyses"
  },
  "... 6 more"
 ],
 "never_removed": [
  "Anything that an open investigation or incident uses, including the capture or session it comes from",
  "... 4 more"
 ]
}
```

## POST /retention/preview

```json
{
 "generated_at": "2026-12-14T06:41:36.376099Z",
 "categories": [
  {
   "category": "captures",
   "enabled": false,
   "keep_days": 90,
   "action": "archive",
   "expired": 0,
   "protected": 0,
   "examples": []
  },
  "... 6 more"
 ],
 "total": 0,
 "never_removed": [
  "Anything that an open investigation or incident uses, including the capture or session it comes from",
  "... 4 more"
 ],
 "confirmation": null
}
```

## POST /reports

Body:

```json
{
 "kind": "model_comparison",
 "format": "csv",
 "record_id": null,
 "parameters": {
  "model_version_ids": [
   "f4196f37-b984-4ce9-a0e0-7843bb5864d2",
   "11b93382-abd4-445c-9b83-ef8ed0970c20",
   "89579637-0d44-4028-808b-7983a58198b9",
   "e31c1b8a-d4da-46ab-8b9d-c87eaa698100",
   "6e08a624-da89-46ee-b10e-2375b344c4d4",
   "7df738b1-de56-442b-b5bf-a6326b49f242",
   "26a6bad1-0fb1-405a-a850-b0237476c2d2",
   "cab45dc0-3de3-400d-82be-37f36d855a73"
  ]
 }
}
```

Answer:

```json
{
 "id": "9512f9bf-b3a5-4b71-9202-1e341f0df881",
 "kind": "model_comparison",
 "format": "csv",
 "title": "Model comparison",
 "parameters": {
  "record_id": null,
  "model_version_ids": [
   "f4196f37-b984-4ce9-a0e0-7843bb5864d2",
   "... 7 more"
  ]
 },
 "details": {
  "references": {
   "models": [
    {
     "id": "f4196f37-b984-4ce9-a0e0-7843bb5864d2",
     "name": "one-class-svm-capture v1",
     "artifact_sha256": "e50f4851f58a5fbc1b0f0026db4b624af85ca151fc046c0ff85284e5fe775195"
    },
    "... 7 more"
   ]
  },
  "main_table_rows": 16,
  "main_table_total": 16,
  "limitations": [
   "The models predict different targets or use different splits. Their scores cannot be ranked against each other.",
   "... 1 more"
  ]
 },
 "file": {
  "original_filename": "model_comparison-20261214-064138-9512f9bf.csv",
  "format": "csv",
  "size_bytes": 1694,
  "sha256": "4abf2dd3ffe54fec809323b18483e106c9648085c3077a0fe852bf912e1e50d1",
  "area": "reports",
  "relative_path": "model_comparison-20261214-064138-9512f9bf.csv"
 },
 "created_at": "2026-12-14T06:41:38.073472Z"
}
```

## GET /captures/{id}

```json
{
 "id": "a359b6f4-952f-460a-8365-689d1d01e1ee",
 "name": "e2e",
 "status": "ready",
 "status_message": null,
 "packet_count": 383,
 "flow_count": 159,
 "first_packet_at": "2023-11-14T22:13:20Z",
 "last_packet_at": "2023-11-14T22:18:00.600000Z",
 "file": {
  "original_filename": "e2e.pcap",
  "format": "pcap",
  "size_bytes": 54740,
  "sha256": "14bdd065ba64ce14863ce8f3682215496641b260f9fa5ab10c99cb0591fd7f56",
  "area": "pcap",
  "relative_path": "86ea0a80eb7348c0a83c8eaedec550d9/e2e.pcap"
 },
 "created_at": "2026-12-14T06:41:12.094635Z",
 "details": {
  "flows": {
   "active": 0,
   "scored": 137,
   "stored": 159,
   "evicted": 0,
   "not_scored": {
    "single_packet": 21,
    "protocol_not_in_training_data": 1
   },
   "terminations": {
    "fin": 36,
    "active_timeout": 123
   },
   "flow_limit_reached": false
  },
  "models": {
   "classifier": {
    "id": "876875b9-3a84-49c3-ad45-cb0d755398dc",
    "name": "lightgbm-class-capture",
    "version": 1
   },
   "anomaly_detector": {
    "id": "89579637-0d44-4028-808b-7983a58198b9",
    "name": "isolation-forest-capture",
    "version": 1
   }
  },
  "packets": 383,
  "timeline": {
   "packets": [
    13,
    "... 93 more"
   ],
   "starts_at": "2023-11-14T22:13:20+00:00",
   "seconds_per_point": 3
  },
  "detections": {
   "detections": {
    "behaviour": 2,
    "flow_rule": 1,
    "window_rule": 1
   },
   "new_alerts": 4,
   "severities": {
    "low": 2,
    "medium": 2
   },
   "engine_seconds": 0.1071
  },
  "link_types": [
   "Ethernet"
  ],
  "wire_bytes": 48588,
  "predictions": {
   "anomalies": {
    "scored": 137,
    "flagged": 0
   },
   "imputed_values": {},
   "inference_seconds": 0.0229,
   "predicted_classes": {
    "DoS": 0,
    "DDoS": 0,
    "Benign": 137,
    "Botnet": 0,
    "Portscan": 0,
    "Webattack": 0,
    "Bruteforce": 0,
    "Infiltration": 0
   },
   "confidence_histogram": {
    "edges": [
     0.0,
     "... 20 more"
    ],
    "counts": [
     0,
     "... 19 more"
    ]
   },
   "mean_latency_ms_per_row": 0.16703
  },
  "flows_sha256": "c44f311368d23fbd281986dda540c61d07da35e7024275ed6e9c882d82a7d4b1",
  "reader_error": null,
  "file_truncated": false,
  "bits_per_second": 1385.26,
  "duration_seconds": 280.6,
  "network_protocols": {
   "IPv4": 383
  },
  "packets_per_second": 1.36,
  "transport_protocols": {
   "TCP": 378,
   "UDP": 3,
   "ICMP": 2
  },
  "undecodable_packets": 0,
  "undecodable_reasons": {},
  "packet_limit_reached": false,
  "top_addresses_by_bytes": {
   "192.0.2.10": 6428,
   "192.0.2.66": 42160,
   "203.0.113.9": 3420,
   "198.51.100.5": 42160,
   "198.51.100.20": 3008
  }
 }
}
```
