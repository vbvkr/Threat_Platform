"""Security operations through the API: rules, detections, alerts, hosts, hunting, cases, validation, retention, reports.

All traffic is generated (see fixtures.py). The models are tiny and trained on generated rows, so predictions mean
nothing here. Where a test needs an attack prediction, it sets one in the disposable database and says so.
"""

import csv
import gzip
import io
import json
import threading
import time
import uuid
from datetime import datetime, timedelta

import fitz
import pytest
from conftest import wait_job
from fixtures import CLIENT, SERVER, START, example_packets, packet, write_capture
from sqlalchemy import func, select, text, update
from test_ml_api import ML, registered, run, split, train  # noqa: F401  (split is a fixture)
from test_monitoring import FakeSource, analysed, read, start_live, wait_until

from app.core import storage
from app.database.base import utcnow
from app.database.session import session_scope
from app.models import (
    Alert,
    AnomalyResult,
    Capture,
    DetectionEvent,
    DetectionRun,
    Host,
    InferenceRun,
    MonitoringSession,
    NetworkFlow,
    Prediction,
    Report,
    ValidationRun,
)
from app.services import monitoring

API = "/api/v1"
SCANNER, TARGET = "192.0.2.66", "198.51.100.5"
SCAN_RULE = {"kind": "window", "filter": {"field": "protocol", "op": "eq", "value": "TCP"}, "group_by": ["src_ip", "dst_ip"], "window_seconds": 60,
             "conditions": [{"metric": "distinct", "field": "dst_port", "value": 20}]}
WEB_RULE = {"kind": "flow", "match": {"all": [{"field": "protocol", "op": "eq", "value": "TCP"}, {"field": "dst_port", "op": "eq", "value": 80}]}}


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json() if response.content else None


def get(client, path, **params):
    return ok(client.get(f"{API}{path}", params=params))


def post(client, path, body=None, status=200):
    return ok(client.post(f"{API}{path}", json=body or {}), status)


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def scan_packets(start=START + 10, ports=40, source=SCANNER):
    """TEST FIXTURE: SYN packets to many ports, each answered by RST. Never sent to a network."""
    frames = []
    for i in range(ports):
        frames += [packet(start + i / 20, source, TARGET, 50_000 + i, 41 + i, flags="S"),
                   packet(start + i / 20 + 0.001, TARGET, source, 41 + i, 50_000 + i, flags="RA")]
    return frames


@pytest.fixture(scope="module")
def rules(client) -> dict:
    """One enabled rule of each kind, created before any capture is analysed."""
    made = {}
    for name, severity, definition in (("Many ports", "high", SCAN_RULE), ("Web traffic", "low", WEB_RULE)):
        rule = post(client, "/rules", {"name": name, "severity": severity, "definition": definition, "description": "test"}, 201)
        assert (rule["status"], rule["current_version"]) == ("draft", 1)
        made[rule["kind"]] = post(client, f"/rules/{rule['id']}/status", {"status": "enabled"})
    return made


@pytest.fixture(scope="module")
def models(client, split):  # noqa: F811
    first = train(client, split, feature_set="capture")["model_version_id"]
    second = train(client, split, "lightgbm", feature_set="capture")["model_version_id"]
    detector = run(client, f"{API}/anomalies/detectors", {"algorithm": "isolation_forest", "split_id": split, "reference_rows": 300,
                                                         "feature_set": "capture", "n_estimators": 20})["model_version_id"]
    for identifier in (first, second, detector):
        registered(client, identifier)
    for identifier in (first, detector):
        ok(client.post(f"{ML}/models/{identifier}/activate"))
    return {"active": first, "other": second, "detector": detector}


@pytest.fixture(scope="module")
def capture(client, rules, models, tmp_path_factory) -> dict:
    path = tmp_path_factory.mktemp("captures") / "scan.pcap"
    write_capture(path, example_packets() + scan_packets())
    return analysed(client, path)


@pytest.fixture(scope="module")
def scan_alert(client, capture) -> dict:
    return get(client, "/alerts", capture_id=capture["id"], source="window_rule")["items"][0]


def counts(client, **params) -> tuple[int, int, int]:
    return tuple(get(client, path, **params)["total"] for path in ("/detections", "/alerts", "/alert-groups"))


# ---------------------------------------------------------------- detection engine

def test_capture_analysis_creates_separate_detections_per_source(client, capture, rules):
    assert capture["details"]["detections"].get("error") is None
    found = {}
    for item in get(client, "/detections", capture_id=capture["id"], page_size=200)["items"]:
        found.setdefault(item["source"], []).append(item)
    assert len(found["window_rule"]) == 1 and len(found["flow_rule"]) == 2  # port 80 of the example and of the scan
    assert {d["detection_type"] for d in found["behaviour"]} >= {"port-fan-out"}
    window = found["window_rule"][0]
    assert (window["src_ip"], window["dst_ip"], window["severity"], window["confidence"]) == (SCANNER, TARGET, "high", None)
    assert (window["score"], window["threshold"]) == (40, 20)
    detail = get(client, f"/detections/{window['id']}")
    assert len(detail["flows"]) == 40 and detail["rule"]["rule_id"] == rules["window"]["id"] and detail["rule"]["version"] == 1
    assert detail["detection"]["evidence"]["flows"] == 40 and detail["alert_id"]
    flow = get(client, f"/detections/{found['flow_rule'][0]['id']}")
    assert flow["detection"]["evidence"]["matched_values"] == {"protocol": "TCP", "dst_port": 80} and len(flow["flows"]) == 1
    for item in (d for group in found.values() for d in group):
        assert item["occurred_at"].startswith("2023-11-14") and item["created_at"] > item["occurred_at"]
        assert item["model_version_id"] or item["rule_version_id"] or item["builtin"]


def test_engine_run_records_versions_and_rule_executions(client, capture, rules, models):
    run_ = get(client, "/detections/runs", capture_id=capture["id"])["items"][0]
    detail = get(client, f"/detections/runs/{run_['id']}")
    assert (detail["status"], detail["creates_alerts"], detail["origin"]) == ("completed", True, "capture")
    assert {m["id"] for m in detail["configuration"]["models"]} == {models["active"], models["detector"]}
    executions = {e["rule_version_id"]: e for e in detail["executions"]}
    assert executions[rules["window"]["current"]["id"]]["matches"] == 1
    assert executions[rules["flow"]["current"]["id"]]["flows_evaluated"] == capture["flow_count"] == 44
    assert get(client, f"/rules/{rules['window']['id']}/executions")["total"] >= 1


def test_processing_again_adds_nothing(client, capture):
    before = counts(client, capture_id=capture["id"])
    for _ in range(2):
        job = wait_job(client, post(client, "/detections/runs", {"capture_id": capture["id"]}, 202)["id"])
        assert job["status"] == "completed", job
    assert counts(client, capture_id=capture["id"]) == before


def test_replay_detects_the_same_without_alerts(client, capture):
    started = post(client, "/monitoring/replays", {"capture_id": capture["id"]}, 202)
    assert wait_job(client, started["job_id"])["status"] == "completed"
    assert get(client, "/alerts", session_id=started["id"])["total"] == 0

    def key(d):
        return d["source"], d["detection_type"], d["occurred_at"], d["src_ip"], d["severity"], d["score"]

    replayed = get(client, "/detections", session_id=started["id"], page_size=200)["items"]
    original = [d for d in get(client, "/detections", capture_id=capture["id"], page_size=200)["items"]]
    assert sorted(map(key, replayed), key=str) == sorted(map(key, original), key=str)
    # Replays never change the operational numbers.
    assert get(client, "/analytics/overview", capture_id=capture["id"])["traffic"]["flows"] == 44


def test_model_and_anomaly_detections(client, capture, models):
    """TEST FIXTURE: one stored prediction and anomaly are changed, because the toy models detect nothing meaningful."""
    with session_scope() as session:
        prediction = session.scalar(select(Prediction).join(NetworkFlow, Prediction.flow_id == NetworkFlow.id).where(
            NetworkFlow.capture_id == uuid.UUID(capture["id"]), NetworkFlow.session_id.is_(None), NetworkFlow.dst_ip == SERVER).limit(1))
        session.execute(update(Prediction).where(Prediction.id == prediction.id).values(predicted="DDoS", confidence=0.65))
        session.execute(update(AnomalyResult).where(AnomalyResult.flow_id == prediction.flow_id).values(is_anomaly=True))
        prediction_id = prediction.id
    for _ in range(2):
        wait_job(client, post(client, "/detections/runs", {"capture_id": capture["id"]}, 202)["id"])
    found = [d for d in get(client, "/detections", capture_id=capture["id"], source="model", page_size=200)["items"] if d["prediction_id"] == prediction_id]
    ddos = [d for d in found if d["detection_type"] == "DDoS"]
    assert len(ddos) == 1 and (ddos[0]["severity"], ddos[0]["confidence"], ddos[0]["score"]) == ("medium", 0.65, None)
    assert "below 0.70" in ddos[0]["severity_basis"]
    anomaly = get(client, "/detections", flow_id=ddos[0]["flow_id"], source="anomaly")["items"][0]
    assert anomaly["severity"] == "low" and anomaly["confidence"] is None and anomaly["model_version_id"] == models["detector"]
    detail = get(client, f"/detections/{ddos[0]['id']}")
    assert detail["model"]["id"] == models["active"] and detail["detection"]["evidence"]["probabilities"]


def test_detection_failure_keeps_the_traffic(client, rules, tmp_path, monkeypatch):
    """The pipeline runs in this process, so that the engine can be made to fail."""
    from app.detection.engine import DetectionEngine
    from app.network.packets import CaptureFile
    from app.services.flow_pipeline import FlowPipeline

    path = tmp_path / "failure.pcap"
    write_capture(path, scan_packets(ports=5))
    with session_scope() as session:
        record = MonitoringSession(kind="live", status="completed", interface="test")
        session.add(record)
        session.flush()
        identifier = record.id

    def fail(*_):
        raise RuntimeError("test failure")

    monkeypatch.setattr(DetectionEngine, "flows", fail)
    pipeline = FlowPipeline("live", session_id=identifier)
    for raw in CaptureFile(path, 1000):
        pipeline.process(raw)
    result = pipeline.finish("end_of_capture")
    assert result["flows"]["stored"] == 5 and "RuntimeError" in result["detections"]["error"]
    with session_scope() as session:
        assert session.scalar(select(DetectionRun.status).where(DetectionRun.session_id == identifier)) == "failed"


def test_live_windows_raise_one_alert_while_running(client, rules, monkeypatch):
    monkeypatch.setattr(monitoring, "WINDOW_SECONDS", 1.0)
    minute = int(time.time() // 60) * 60 - 60  # The scan lies in one complete minute in the past.
    frames = []
    for i in range(25):  # RST does not end a flow at once, so each flow is closed by FIN.
        frames += [packet(minute + i / 10, SCANNER, TARGET, 40_000 + i, 100 + i, flags="S"), packet(minute + i / 10 + 0.01, TARGET, SCANNER, 100 + i, 40_000 + i, flags="FA"),
                   packet(minute + i / 10 + 0.02, SCANNER, TARGET, 40_000 + i, 100 + i, flags="FA")]
    identifier = str(start_live(FakeSource(frames)))
    wait_until(lambda: get(client, "/alerts", session_id=identifier, source="window_rule")["total"] == 1)
    assert read(client, identifier)["status"] == "running"
    time.sleep(2.5)  # further evaluations of the same window
    post(client, f"/monitoring/live/{identifier}/stop")
    assert get(client, "/alerts", session_id=identifier, source="window_rule")["total"] == 1
    hosts = get(client, "/hosts", session_id=identifier)["items"]
    assert {h["ip"] for h in hosts} == {SCANNER, TARGET} and all(h["capture_id"] is None for h in hosts)


# ---------------------------------------------------------------- rule workbench

def test_rule_versions_states_and_history(client):
    rule = post(client, "/rules", {"name": "Versioned", "severity": "low", "definition": WEB_RULE}, 201)
    path = f"/rules/{rule['id']}"
    unchanged = ok(client.patch(f"{API}{path}", json={"severity": "low", "name": "Versioned rule"}))
    assert unchanged["current_version"] == 1 and unchanged["name"] == "Versioned rule"
    changed = {"kind": "flow", "match": {"field": "dst_port", "op": "eq", "value": 443}}
    edited = ok(client.patch(f"{API}{path}", json={"definition": changed, "change_note": "HTTPS"}))
    assert edited["current_version"] == 2 and [v["definition"]["match"] for v in edited["versions"]][0] == rule["versions"][0]["definition"]["match"]
    assert post(client, f"{path}/versions/1/restore")["current_version"] == 1
    assert ok(client.patch(f"{API}{path}", json={"severity": "high"}))["current_version"] == 3
    assert code(client.patch(f"{API}{path}", json={"definition": SCAN_RULE})) == (422, "kind_fixed")
    assert code(client.post(f"{API}{path}/status", json={"status": "disabled"})) == (409, "invalid_transition")
    assert code(client.post(f"{API}/rules", json={"name": "Versioned rule", "severity": "low", "definition": WEB_RULE})) == (409, "name_in_use")
    for status in ("enabled", "disabled", "archived"):
        assert post(client, f"{path}/status", {"status": status})["status"] == status
    assert code(client.patch(f"{API}{path}", json={"severity": "low"})) == (409, "rule_archived")
    actions = [a["action"] for a in get(client, f"{path}/history", order="asc")["items"]]
    assert actions == ["created", "renamed", "version_added", "version_restored", "version_added", "enabled", "disabled", "archived"]
    ok(client.delete(f"{API}{path}"), 204)
    assert client.get(f"{API}{path}").status_code == 404


def test_rules_with_detections_cannot_be_deleted(client, capture, rules):
    assert code(client.delete(f"{API}/rules/{rules['window']['id']}")) == (409, "rule_in_use")


def test_rule_validation_endpoint(client):
    assert post(client, "/rules/validate", {"definition": SCAN_RULE})["fields_used"] == ["protocol", "src_ip", "dst_ip", "dst_port"]
    bad = client.post(f"{API}/rules/validate", json={"definition": {"kind": "flow", "match": {"field": "os.system", "op": "eq", "value": 1}}})
    assert bad.status_code == 422
    fields = {f["field"] for f in get(client, "/rules/fields")["fields"]}
    assert {"protocol", "src_ip", "dst_port", "total_bytes", "duration_seconds", "tcp_flag:SYN"} <= fields


def test_dry_runs_compare_without_creating_anything(client, capture, rules):
    before = counts(client)
    result = post(client, "/rules/tests", {
        "candidates": [{"rule_id": rules["window"]["id"], "thresholds": [20, 40, 41]}, {"definition": WEB_RULE, "name": "draft"}],
        "selection": {"capture_ids": [capture["id"]]}}, 201)
    matches = {e["result"]["candidate"]: e["matches"] for e in result["executions"]}
    assert sorted(matches.values()) == [0, 1, 1, 2] and result["summary"]["flows"] == 44
    comparison = {c["candidate"]: c for c in result["summary"]["comparison"]}
    assert comparison["draft"]["only_candidate"] == 1 and comparison["draft"]["flows_in_both"] == 1
    assert result["executions"][0]["result"]["examples"][0]["flow_ids"]
    assert counts(client) == before and not result["creates_alerts"]
    assert get(client, f"/rules/tests/{result['id']}")["id"] == result["id"] and get(client, "/rules/tests")["total"] >= 1
    empty = post(client, "/rules/tests", {"candidates": [{"definition": SCAN_RULE}], "selection": {"capture_ids": [str(uuid.uuid4())]}}, 201)
    assert empty["executions"][0]["matches"] == 0


# ---------------------------------------------------------------- alerts

def test_alert_lifecycle_and_history(client, capture):
    alert = get(client, "/alerts", capture_id=capture["id"], source="flow_rule")["items"][0]
    path = f"/alerts/{alert['id']}/status"
    assert post(client, path, {"status": "acknowledged"})["status"] == "acknowledged"
    assert code(client.post(f"{API}{path}", json={"status": "resolved"})) == (422, "note_required")
    assert post(client, path, {"status": "resolved", "note": "expected"})["resolution_note"] == "expected"
    assert code(client.post(f"{API}{path}", json={"status": "acknowledged"})) == (409, "invalid_transition")
    assert post(client, path, {"status": "investigating"})["resolution_note"] is None
    history = get(client, f"/alerts/{alert['id']}/history")
    assert [(h["details"]["from"], h["details"]["to"]) for h in history] == [
        ("new", "acknowledged"), ("acknowledged", "resolved"), ("resolved", "investigating")]


def test_alert_filters_sorting_and_pages(client, capture):
    everything = get(client, "/alerts", capture_id=capture["id"], page_size=200, sort="severity")
    order = ["info", "low", "medium", "high", "critical"]
    ranks = [order.index(a["severity"]) for a in everything["items"]]
    assert ranks == sorted(ranks, reverse=True) and "info" not in {a["severity"] for a in everything["items"]}
    page = get(client, "/alerts", capture_id=capture["id"], page_size=2, page=2, sort="severity")
    assert [a["id"] for a in page["items"]] == [a["id"] for a in everything["items"][2:4]] and page["total"] == everything["total"]
    assert get(client, "/alerts", search="Many ports: from", capture_id=capture["id"])["total"] == 1
    assert get(client, "/alerts", address=SCANNER, severity="high", capture_id=capture["id"])["total"] == 1
    assert get(client, "/alerts", time_to="2020-01-01T00:00:00Z")["total"] == 0
    assert client.get(f"{API}/alerts", params={"time_to": "2020-01-01T00:00:00"}).status_code == 422
    assert code(client.get(f"{API}/alerts", params={"address": "1.2"})) == (422, "invalid_address")


def test_groups_join_only_the_same_pair_and_detector(client, rules, models, tmp_path):
    """Three scans: two close in time from one host, one from another host with the same detection type."""
    path = tmp_path / "groups.pcap"
    write_capture(path, scan_packets(START, 25) + scan_packets(START + 300, 25) + scan_packets(START + 305, 25, "192.0.2.77") + scan_packets(START + 4000, 25))
    identifier = analysed(client, path)["id"]
    groups = get(client, "/alert-groups", capture_id=identifier, source="window_rule", sort="first_occurrence", order="asc")["items"]
    assert [(g["src_ip"], g["alert_count"]) for g in groups] == [(SCANNER, 2), ("192.0.2.77", 1), (SCANNER, 1)]
    assert groups[0]["first_occurrence"] < groups[0]["last_occurrence"]
    detail = get(client, f"/alert-groups/{groups[0]['id']}")
    assert detail["alerts_by_status"] == {"new": 2} and groups[1]["id"] in {g["id"] for g in detail["related_groups"]}
    assert len(get(client, "/alerts", group_id=groups[0]["id"])["items"]) == 2  # The originals are kept.
    assert post(client, f"/alert-groups/{groups[0]['id']}/status", {"status": "false_positive", "note": "our own scanner"}) == {"updated": 2, "status": "false_positive"}
    assert code(client.post(f"{API}/alert-groups/{groups[0]['id']}/status", json={"status": "acknowledged"})) == (409, "nothing_to_change")
    others = [a["id"] for a in get(client, "/alerts", capture_id=identifier, status="new")["items"]][:2]
    assert post(client, "/alerts/status", {"alert_ids": others, "status": "acknowledged"})["updated"] == 2
    decided = get(client, "/alerts", group_id=groups[0]["id"])["items"][0]["id"]
    assert client.post(f"{API}/alerts/status", json={"alert_ids": [others[0], decided], "status": "acknowledged"}).status_code == 409
    ok(client.delete(f"{API}/captures/{identifier}"), 204)
    assert get(client, "/alert-groups", capture_id=identifier)["total"] == 0


# ---------------------------------------------------------------- hosts, topology, hunting

def test_hosts_show_only_observed_facts(client, capture):
    hosts = {h["ip"]: h for h in get(client, "/hosts", capture_id=capture["id"], page_size=200)["items"]}
    assert set(hosts) == {CLIENT, SERVER, SCANNER, TARGET}
    scanner = hosts[SCANNER]
    assert (scanner["flows_as_source"], scanner["flows_as_destination"], scanner["protocols"]) == (40, 0, {"TCP": 40})
    detail = get(client, f"/hosts/{scanner['id']}")
    assert detail["related"]["detections_by_source"]["window_rule"] == 1 and not {"os", "operating_system"} & set(detail)
    # Every fixture frame carries the same two MAC addresses, which the inventory points out.
    assert any(n > 1 for n in detail["related"]["addresses_sharing_mac"].values()) and detail["related"]["mac_note"]
    assert get(client, f"/hosts/{scanner['id']}/flows")["total"] == 40
    with session_scope() as session:
        replays = select(MonitoringSession.id).where(MonitoringSession.kind == "replay")
        assert session.scalar(select(func.count()).select_from(Host).where(Host.session_id.in_(replays))) == 0


def test_topology(client, capture):
    graph = get(client, "/topology", capture_id=capture["id"])
    edges = {(e["data"]["source"], e["data"]["target"]): e["data"] for e in graph["elements"]["edges"]}
    assert edges[(SCANNER, TARGET)]["flows"] == 40 and edges[(SCANNER, TARGET)]["highest_severity"] == "high"
    assert {n["data"]["id"] for n in graph["elements"]["nodes"]} == {CLIENT, SERVER, SCANNER, TARGET}
    around = get(client, "/topology", capture_id=capture["id"], address=CLIENT, depth=2)
    assert {n["data"]["id"] for n in around["elements"]["nodes"]} == {CLIENT, SERVER}
    limited = get(client, "/topology", capture_id=capture["id"], max_edges=1)
    assert limited["truncated"] and limited["shown_edges"] == 1 and limited["total_edges"] == 2
    suspicious = get(client, "/topology", capture_id=capture["id"], suspicious_only=True, address=SCANNER)
    assert suspicious["shown_edges"] == 1
    assert get(client, "/topology", capture_id=capture["id"], time_to="2020-01-01T00:00:00Z")["elements"]["edges"] == []
    assert code(client.get(f"{API}/topology")) == (422, "one_source")


def hunt(client, entity, where, **extra):
    return post(client, "/hunting/search", {"query": {"entity": entity, "where": where, **extra.pop("query", {})}, **extra})


def test_hunting_over_every_entity(client, capture):
    here = {"field": "capture_id", "op": "eq", "value": capture["id"]}
    flows = hunt(client, "flows", {"all": [here, {"field": "detection_source", "op": "eq", "value": "window_rule"}]}, page_size=5, query={"sort": "wire_bytes"})
    assert (flows["total"], len(flows["items"]), flows["entity"]) == (40, 5, "flows")
    assert hunt(client, "flows", {"all": [here, {"field": "tcp_flag:RST", "op": "gte", "value": 1}]})["total"] == 40
    assert hunt(client, "flows", {"all": [here, {"field": "dst_port", "op": "is_missing"}]})["total"] == 1  # ICMP
    assert hunt(client, "flows", {"all": [here, {"not": {"field": "ip", "op": "eq", "value": SCANNER}}]})["total"] == 4
    replays = {"field": "src_ip", "op": "eq", "value": SCANNER}
    assert hunt(client, "flows", {"all": [here, replays]}, query={"include_replays": True})["total"] > 40
    alerts = hunt(client, "alerts", {"all": [here, {"field": "severity", "op": "in", "value": ["high", "critical"]}]})
    assert alerts["items"][0]["detection"]["source"] == "window_rule"
    assert hunt(client, "detections", {"all": [here, {"field": "confidence", "op": "is_missing"}, {"field": "source", "op": "eq", "value": "model"}]})["total"] == 0
    hosts = hunt(client, "hosts", {"all": [here, {"field": "detection_type", "op": "eq", "value": "Many ports"}]})
    assert {h["ip"] for h in hosts["items"]} == {SCANNER, TARGET}
    assert hunt(client, "hosts", {"all": [here, {"field": "mac", "op": "contains", "value": "02:00"}]})["total"] == 4
    assert client.post(f"{API}/hunting/search", json={"query": {"entity": "jobs"}}).status_code == 422


def test_saved_searches(client, capture):
    query = {"entity": "flows", "where": {"field": "src_ip", "op": "eq", "value": SCANNER}, "sort": "started_at", "order": "asc"}
    saved = post(client, "/hunting/saved-searches", {"name": "Scanner", "query": query}, 201)
    path = f"/hunting/saved-searches/{saved['id']}"
    assert code(client.post(f"{API}/hunting/saved-searches", json={"name": "Scanner", "query": query})) == (409, "name_in_use")
    result = post(client, f"{path}/run?page_size=10")
    assert result["total"] >= 40 and len(result["items"]) == 10
    history = get(client, "/hunting/history", saved_search_id=saved["id"])
    assert history["items"][0]["total"] == result["total"] and history["items"][0]["query"]["entity"] == "flows"
    renamed = ok(client.put(f"{API}{path}", json={"name": "Scanner 2", "query": {"entity": "alerts"}}))
    assert renamed["query"]["entity"] == "alerts" and get(client, "/hunting/saved-searches")["total"] == 1
    assert client.put(f"{API}{path}", json={"name": "x", "query": {"entity": "alerts", "sort": "nope"}}).status_code == 422
    ok(client.delete(f"{API}{path}"), 204)
    assert client.get(f"{API}{path}").status_code == 404


def test_hunting_exports(client, capture):
    for entity, column in (("flows", "src_ip"), ("alerts", "title"), ("detections", "source"), ("hosts", "ip")):
        where = {"field": "capture_id", "op": "eq", "value": capture["id"]}
        response = client.post(f"{API}/hunting/export", json={"query": {"entity": entity, "where": where}})
        rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
        assert response.headers["X-Export-Truncated"] == "false" and rows and rows[0][column]
        assert len(rows) == hunt(client, entity, where)["total"]


def test_connections_follow_host_to_case(client, capture, scan_alert):
    case = post(client, "/investigations", {"title": "Graph", "alert_ids": [scan_alert["id"]]}, 201)
    host = next(h for h in get(client, "/hosts", capture_id=capture["id"])["items"] if h["ip"] == SCANNER)
    graph = get(client, f"/hunting/connections/host/{host['id']}", limit=100)
    kinds = {n["data"]["kind"] for n in graph["elements"]["nodes"]}
    assert {"host", "flow", "prediction", "detection", "alert", "investigation"} <= kinds
    identifiers = {n["data"]["id"] for n in graph["elements"]["nodes"]}
    assert all({e["data"]["source"], e["data"]["target"]} <= identifiers for e in graph["elements"]["edges"])
    small = get(client, f"/hunting/connections/investigation/{case['id']}", limit=5)
    assert "flows" in small["truncated"]
    assert get(client, f"/hunting/connections/alert/{scan_alert['id']}")["start"]["kind"] == "alert"
    assert code(client.get(f"{API}/hunting/connections/flow/abc")) == (422, "invalid_id")


# ---------------------------------------------------------------- investigations, incidents, timeline

@pytest.fixture(scope="module")
def cases(client, capture, scan_alert) -> dict:
    """Detection, alert, investigation and incident as one connected workflow."""
    investigation = post(client, "/investigations", {"title": "Port scan", "severity": "high", "owner": "Night shift", "alert_ids": [scan_alert["id"]]}, 201)
    incident = post(client, "/incidents", {"title": "Reconnaissance", "severity": "high", "investigation_ids": [investigation["id"]]}, 201)
    return {"investigation": investigation, "incident": incident}


def test_flow_lists_show_the_original_outcome(client, capture):
    items = get(client, "/flows", capture_id=capture["id"], page_size=200)["items"]
    scored = [f for f in items if not f["not_scored_reason"]]
    assert scored and all(f["predicted"] and 0 < f["confidence"] <= 1 for f in scored)
    assert all(f["predicted"] is None and f["confidence"] is None for f in items if f["not_scored_reason"])
    flow = scored[0]
    detail = get(client, f"/flows/{flow['id']}")
    assert detail["prediction"]["predicted"] == flow["predicted"]
    assert all("predicted" in f for f in detail["related_flows_between_same_hosts"])
    later = get(client, "/flows", capture_id=capture["id"], time_from="2100-01-01T00:00:00Z")
    assert later["total"] == 0


def test_investigation_workflow(client, capture, scan_alert, cases):
    path = f"/investigations/{cases['investigation']['id']}"
    assert cases["investigation"]["reference"].startswith("INV-")
    assert get(client, f"/alerts/{scan_alert['id']}")["status"] == "investigating"
    flow = get(client, "/flows", capture_id=capture["id"], address=SCANNER)["items"][0]
    host = next(h for h in get(client, "/hosts", capture_id=capture["id"])["items"] if h["ip"] == SCANNER)
    for kind, identifier in (("flow", flow["id"]), ("host", host["id"])):
        first = post(client, f"{path}/links", {"kind": kind, "id": identifier}, 201)
        assert post(client, f"{path}/links", {"kind": kind, "id": identifier}, 201)["id"] == first["id"]
    assert code(client.post(f"{API}{path}/links", json={"kind": "investigation", "id": cases["incident"]["id"]})) == (422, "incident_only")
    assert code(client.post(f"{API}{path}/links", json={"kind": "flow", "id": str(uuid.uuid4())})) == (422, "invalid_id")
    post(client, f"{path}/notes", {"text": "=SUM(1) looks like a scan"}, 201)
    post(client, f"{path}/findings", {"title": "Scan confirmed", "severity": "medium", "verdict": "confirmed_malicious"}, 201)
    edited = ok(client.patch(f"{API}{path}", json={"owner": None, "description": "Forty ports"}))
    assert edited["owner"] is None and edited["severity"] == "high"
    assert code(client.patch(f"{API}{path}", json={"title": None})) == (422, "value_required")
    detail = get(client, path)
    assert [x["kind"] for x in detail["links"]] == ["alert", "flow", "host"] and detail["incidents"][0]["id"] == cases["incident"]["id"]
    assert (len(detail["notes"]), len(detail["findings"])) == (1, 1)
    assert get(client, "/investigations", search="port scan")["total"] == 1
    assert client.get(f"{API}/incidents/{cases['investigation']['id']}").status_code == 404


def test_evidence_files_are_kept_unchanged(client, cases):
    path = f"/investigations/{cases['investigation']['id']}/evidence"
    response = client.post(f"{API}{path}/files", files={"file": ("../../evil name.exe", b"MZ harmless test")}, data={"title": "Sample"})
    evidence = ok(response, 201)
    assert evidence["file"]["area"] == "evidence" and ".." not in evidence["file"]["relative_path"]
    assert get(client, f"{path}/{evidence['id']}/verify")["intact"] is True
    download = client.get(f"{API}{path}/{evidence['id']}/download")
    assert download.content == b"MZ harmless test" and download.headers["content-type"] == "application/octet-stream"
    stored = storage.resolve("evidence", evidence["file"]["relative_path"])
    with pytest.raises(PermissionError):
        stored.write_bytes(b"changed")
    stored.chmod(0o600)
    stored.write_bytes(b"changed")
    assert get(client, f"{path}/{evidence['id']}/verify")["intact"] is False
    assert code(client.post(f"{API}{path}/files", files={"file": ("empty.txt", b"")})) == (422, "empty_file")


def test_evidence_protects_its_source(client, capture, cases):
    path = f"/incidents/{cases['incident']['id']}/evidence/references"
    evidence = post(client, path, {"kind": "capture", "id": capture["id"]}, 201)
    assert evidence["sha256"] == capture["file"]["sha256"]
    assert code(client.post(f"{API}{path}", json={"kind": "report", "id": str(uuid.uuid4())}))[0] == 404
    assert code(client.delete(f"{API}/captures/{capture['id']}")) == (409, "evidence_in_use")


def test_incident_lifecycle(client):
    incident = post(client, "/incidents", {"title": "Lifecycle"}, 201)
    path = f"/incidents/{incident['id']}"
    assert incident["reference"].startswith("INC-") and incident["allowed_statuses"] == ["contained", "in_progress", "resolved"]
    for status in ("in_progress", "contained"):
        assert post(client, f"{path}/status", {"status": status})["status"] == status
    assert code(client.post(f"{API}{path}/status", json={"status": "resolved"})) == (422, "resolution_required")
    resolved = post(client, f"{path}/status", {"status": "resolved", "resolution": "Blocked by hand"})
    assert resolved["resolved_at"] and resolved["resolution"] == "Blocked by hand"
    assert post(client, f"{path}/status", {"status": "closed"})["resolution"]
    assert code(client.post(f"{API}{path}/notes", json={"text": "late"})) == (409, "case_closed")
    reopened = post(client, f"{path}/status", {"status": "in_progress"})
    assert reopened["resolved_at"] is None
    assert [h["action"] for h in get(client, f"{path}/history", order="asc")["items"]] == ["created", "in_progress", "contained", "resolved", "closed", "reopened"]
    other = post(client, "/investigations", {"title": "No containment"}, 201)
    assert code(client.post(f"{API}/investigations/{other['id']}/status", json={"status": "contained"})) == (409, "invalid_transition")


def test_timeline_agrees_with_its_sources(client, capture, cases, scan_alert):
    timeline = get(client, "/timeline", capture_id=capture["id"], page_size=200, order="asc")
    times = [datetime.fromisoformat(e["occurred_at"]) for e in timeline["items"]]
    assert times == sorted(times)
    number = {c: sum(e["category"] == c for e in timeline["items"]) for c in ("window_rule_match", "alert_created", "model_detection")}
    assert number["window_rule_match"] == 1
    assert number["alert_created"] == get(client, "/alerts", capture_id=capture["id"])["total"]
    assert number["model_detection"] == get(client, "/detections", capture_id=capture["id"], source="model")["total"]
    traffic = next(e for e in timeline["items"] if e["category"] == "alert_created")
    assert traffic["recorded_at"] > traffic["occurred_at"] and traffic["time_meaning"] == "network traffic"
    incident = get(client, "/timeline", case_id=cases["incident"]["id"], page_size=200)["items"]
    categories = {e["category"] for e in incident}
    assert {"incident_activity", "investigation_activity", "alert_activity", "window_rule_match"} <= categories
    assert all(e["severity"] in ("high", "critical") for e in get(client, "/timeline", minimum_severity="high")["items"])
    only = get(client, "/timeline", category=["rule_activity"])["items"]
    assert only and {e["category"] for e in only} == {"rule_activity"}
    from app.services.timeline import ALL

    everything = get(client, "/timeline")["total"]
    assert everything == sum(get(client, "/timeline", category=[c])["total"] for c in ALL)
    assert get(client, "/timeline", address="203.0.113.99")["total"] == 0
    second = get(client, "/timeline", capture_id=capture["id"], page_size=3, page=2, order="asc")
    assert [e["record_id"] for e in second["items"]] == [e["record_id"] for e in timeline["items"][3:6]]


# ---------------------------------------------------------------- Validation Lab

def validated(client, body, expected="completed") -> dict:
    started = post(client, "/validation-runs", body, 202)
    job = wait_job(client, started["job_id"], 120)
    assert job["status"] == expected, job
    return get(client, f"/validation-runs/{started['id']}")


@pytest.fixture(scope="module")
def replay_run(client, capture, models) -> dict:
    return validated(client, {"kind": "replay", "name": "Replay", "capture_id": capture["id"], "unlabelled_is_benign": True,
                              "labels": [{"match": {"field": "src_ip", "op": "eq", "value": SCANNER}, "label": "Portscan"}]})


def test_dataset_validation_measures_labelled_rows(client, models):
    body = {"kind": "dataset", "name": "Labelled rows", "model_version_id": models["active"], "selection": {"rows_per_label": 30, "classes": ["DDoS", "DoS"]}}
    result = validated(client, body)
    candidate = result["results"]["candidates"][0]
    measured = candidate["attack_detection"]
    assert result["results"]["evaluation_type"] == "offline_labelled_dataset" and result["split_id"]
    assert measured["records"] == result["results"]["selection"]["rows"] == sum(measured[k] for k in ("true_positives", "false_positives", "true_negatives", "false_negatives"))
    assert measured["precision"] == pytest.approx(measured["true_positives"] / (measured["true_positives"] + measured["false_positives"]), abs=1e-5)
    matrix = candidate["classes"]["confusion_matrix"]["rows_true_columns_predicted"]
    assert sum(map(sum, matrix)) == measured["records"] and len(result["limitations"]) == 3
    page = get(client, f"/validation-runs/{result['id']}/results", outcome="true_positive", page_size=200)
    assert page["total"] == min(100, measured["true_positives"]) and page["items"][0]["source_row"] is not None
    again = validated(client, body)
    assert again["results"]["candidates"][0]["attack_detection"] == measured
    assert code(client.post(f"{API}/validation-runs", json={**body, "selection": {"classes": ["Nope"]}})) == (422, "unknown_classes")
    assert client.post(f"{API}/validation-runs", json={**body, "selection": {"subset": "train"}}).status_code == 422


def test_replay_validation_uses_the_given_truth(client, capture, replay_run, models):
    results = replay_run["results"]
    assert results["evaluation_type"] == "offline_capture_replay" and results["flows"] == results["labelled_flows"] == 44
    rule = next(c for c in results["candidates"] if c["candidate"] == "window_rule: Many ports")
    assert (rule["attack_detection"]["true_positives"], rule["attack_detection"]["false_positives"]) == (40, 0)
    assert rule["attack_detection"]["recall"] == 1.0
    assert results["flows_sha256"] == capture["details"]["flows_sha256"]
    assert results["latency"]["traffic_time_to_detection"]["maximum_seconds"] >= 1.9
    assert get(client, "/alerts", session_id=replay_run["session_id"])["total"] == 0
    assert replay_run["model_version_id"] == models["active"]
    other = validated(client, {"kind": "replay", "name": "Other model", "capture_id": capture["id"], "model_version_id": models["other"], "rule_version_ids": []})
    assert other["results"]["ground_truth"] is None and all(c["attack_detection"] is None for c in other["results"]["candidates"])
    assert not any(c["candidate"].startswith(("window_rule", "flow_rule")) for c in other["results"]["candidates"])
    assert "No ground truth" in other["limitations"][0]


def test_rule_validation_on_rows_and_flows(client, capture, rules, split):  # noqa: F811
    draft = {"kind": "flow", "match": {"field": "duration_seconds", "op": "lt", "value": 2.5}}
    on_rows = validated(client, {"kind": "rules", "name": "Rows", "candidates": [{"definition": draft, "name": "short"}], "rows": {"rows_per_label": 20}})
    measured = on_rows["results"]["candidates"][0]
    assert measured["attack_detection"]["records"] == 80 == on_rows["results"]["records"] and len(measured["per_label"]) == 4
    on_flows = validated(client, {
        "kind": "rules", "name": "Flows", "candidates": [{"rule_id": rules["window"]["id"], "thresholds": [20, 41]}], "flows": {"capture_ids": [capture["id"]]},
        "labels": [{"match": {"field": "src_ip", "op": "eq", "value": SCANNER}, "label": "Portscan"}], "unlabelled_is_benign": True})
    assert [c["attack_detection"]["recall"] for c in on_flows["results"]["candidates"]] == [1.0, 0.0]
    refused = {"kind": "rules", "name": "x", "rows": {}, "candidates": [{"rule_id": rules["window"]["id"]}]}
    assert code(client.post(f"{API}/validation-runs", json=refused)) == (422, "no_timestamps")
    unavailable = {**refused, "candidates": [{"definition": WEB_RULE}]}
    assert code(client.post(f"{API}/validation-runs", json=unavailable)) == (422, "fields_unavailable")


def test_validation_is_separate_from_operations(client, replay_run):
    overview = get(client, "/analytics/overview")
    assert replay_run["id"] in {v["id"] for v in overview["validations"]}
    with session_scope() as session:
        replays = select(MonitoringSession.id).where(MonitoringSession.kind == "replay")
        operational = session.scalar(select(func.count()).select_from(NetworkFlow).where(NetworkFlow.session_id.is_(None) | NetworkFlow.session_id.not_in(replays)))
    assert overview["traffic"]["flows"] == operational


def test_cancelled_validation_is_closed(client, capture):
    with session_scope() as session:  # A run whose job is still waiting.
        from app.services import jobs

        record = ValidationRun(name="Waiting", kind="replay", configuration={}, capture_id=uuid.UUID(capture["id"]))
        session.add(record)
        session.flush()
        job = jobs.enqueue(session, "validation_run", {"validation_run_id": str(record.id)})
        record.job_id, identifier = job.id, record.id
        session.flush()
        jobs.finish(session, job, "cancelled", error_message="Cancelled before it started.")
    assert get(client, f"/validation-runs/{identifier}")["status"] == "cancelled"
    ok(client.delete(f"{API}/validation-runs/{identifier}"), 204)


# ---------------------------------------------------------------- re-analysis

@pytest.fixture(scope="module")
def comparison(client, capture, models) -> dict:
    started = post(client, "/historical-analyses", {"capture_id": capture["id"], "model_version_id": models["other"]}, 202)
    job = wait_job(client, started["job_id"], 120)
    assert job["status"] == "completed", job
    return get(client, f"/historical-analyses/{started['id']}")


def test_reanalysis_keeps_the_original(client, capture, models, comparison):
    result = comparison["comparison"]
    assert result["level"] == "model_classes" and not result["same_model"] and comparison["source_sha256"] == capture["file"]["sha256"]
    assert result["compared_records"] == sum(t["records"] for t in result["transitions"]) == capture["details"]["flows"]["scored"]
    assert result["changed"] == sum(t["records"] for t in result["transitions"] if t["from"] != t["to"])
    changes = get(client, f"/historical-analyses/{comparison['id']}/changes")
    assert changes["total"] == result["changed"]
    baseline = get(client, f"/inference/runs/{comparison['baseline_run_id']}")
    assert baseline["source"] == "capture" and baseline["model_version_id"] == models["active"]
    # The flow inspector still shows the original prediction, not one of two at random.
    flow = next(f for f in get(client, "/flows", capture_id=capture["id"], page_size=200)["items"] if not f["not_scored_reason"])
    assert get(client, f"/flows/{flow['id']}")["prediction"]["model_version_id"] == models["active"]
    assert get(client, "/analytics/overview", capture_id=capture["id"])["predictions"]["scored_flows"] == result["compared_records"]


def test_same_model_gives_the_same_result(client, tmp_path, models, rules):
    path = tmp_path / "same.pcap"
    write_capture(path, example_packets()[:10])
    item = analysed(client, path)
    started = post(client, "/historical-analyses", {"capture_id": item["id"]}, 202)
    wait_job(client, started["job_id"], 120)
    result = get(client, f"/historical-analyses/{started['id']}")["comparison"]
    assert result["same_model"] and result["changed"] == 0 and result["confidence"]["largest_change"] < 1e-6
    ok(client.delete(f"{API}/captures/{item['id']}"), 204)
    assert client.get(f"{API}/historical-analyses/{started['id']}").status_code == 404


def test_different_classes_are_not_compared_as_equal(client, capture, models, split):  # noqa: F811
    binary = train(client, split, feature_set="capture", target="binary", name="two-classes")["model_version_id"]
    registered(client, binary)
    started = post(client, "/historical-analyses", {"capture_id": capture["id"], "model_version_id": binary}, 202)
    wait_job(client, started["job_id"], 120)
    result = get(client, f"/historical-analyses/{started['id']}")["comparison"]
    assert result["level"] == "attack_or_benign" and result["confidence"] is None and "different classes" in result["notes"][0]
    full = train(client, split)["model_version_id"]
    registered(client, full)
    assert code(client.post(f"{API}/historical-analyses", json={"capture_id": capture["id"], "model_version_id": full})) == (422, "incompatible_model")
    assert code(client.post(f"{API}/historical-analyses", json={})) == (422, "one_source")


# ---------------------------------------------------------------- analytics

def test_overview_matches_the_records(client, capture, cases):
    overview = get(client, "/analytics/overview", capture_id=capture["id"])
    alerts = get(client, "/alerts", capture_id=capture["id"])["total"]
    assert overview["alerts"]["total"] == alerts == sum(overview["alerts"]["by_severity"].values())
    assert overview["suspicious_flows"] == hunt(client, "flows", {"all": [
        {"field": "capture_id", "op": "eq", "value": capture["id"]}, {"field": "severity", "op": "in", "value": ["low", "medium", "high", "critical"]}]})["total"]
    assert overview["predictions"]["scored_flows"] == overview["predictions"]["predicted_normal"] + overview["predictions"]["predicted_malicious"]
    assert overview["monitoring"]["live"] is False and overview["incidents"]["open"] >= 1 and {m["slot"] for m in overview["models"]} >= {"capture-classifier"}
    empty = get(client, "/analytics/overview", time_to="2020-01-01T00:00:00Z")
    assert empty["traffic"]["flows"] == empty["alerts"]["total"] == 0


def test_detection_filters_limit_alerts_but_not_traffic(client, capture):
    everything = get(client, "/analytics/overview", capture_id=capture["id"])
    for name in ("source", "severity", "detection_type"):
        alert = get(client, "/alerts", capture_id=capture["id"])["items"][0]
        value = alert["severity"] if name == "severity" else alert["detection"][name]
        overview = get(client, "/analytics/overview", capture_id=capture["id"], **{name: value})
        assert overview["alerts"]["total"] == get(client, "/alerts", capture_id=capture["id"], **{name: value})["total"] > 0
        assert overview["traffic"] == everything["traffic"] and overview["predictions"] == everything["predictions"]
    assert client.get(f"{API}/analytics/overview", params={"source": "guess"}).status_code == 422


def test_trends_add_up(client, capture):
    trends = get(client, "/analytics/trends", capture_id=capture["id"], interval="minute")
    assert sum(p["flows"] for p in trends["traffic"]) == 44
    assert get(client, "/analytics/trends", capture_id=capture["id"], interval="auto")["traffic"] == trends["traffic"]
    assert get(client, "/analytics/trends", time_to="2020-01-01T00:00:00Z", interval="auto")["traffic"] == []
    assert sum(p["count"] for p in trends["alerts"]) == get(client, "/alerts", capture_id=capture["id"])["total"]
    statistics = get(client, "/analytics/detections", capture_id=capture["id"])
    assert sum(f["count"] for f in statistics["frequency"]) == get(client, "/detections", capture_id=capture["id"])["total"]
    assert SCANNER in {a["address"] for a in statistics["top_sources"]}
    assert get(client, "/analytics/cases")["incidents"]["total"] >= 1 and get(client, "/analytics/validations")["runs"]
    assert "not accuracy" in get(client, "/analytics/models")["note"]
    assert code(client.get(f"{API}/analytics/trends", params={"interval": "minute"})) == (422, "interval_too_small")
    assert code(client.get(f"{API}/analytics/overview", params={"time_from": "2026-01-02T00:00:00Z", "time_to": "2026-01-01T00:00:00Z"})) == (422, "invalid_range")


# ---------------------------------------------------------------- reports

@pytest.fixture(scope="module")
def report_requests(client, capture, cases, replay_run, comparison, models):
    datasets = get(client, "/datasets")["items"]
    version = ok(client.get(f"{API}/datasets/{datasets[0]['id']}"))["current"]["id"]
    return {
        "dataset_profile": {"record_id": version}, "model_evaluation": {"record_id": models["active"]},
        "model_comparison": {"parameters": {"model_version_ids": [models["active"], models["other"]]}}, "capture": {"record_id": capture["id"]},
        "session": {"record_id": replay_run["session_id"]}, "alerts": {"parameters": {"capture_id": capture["id"]}},
        "investigation": {"record_id": cases["investigation"]["id"]}, "incident": {"record_id": cases["incident"]["id"]},
        "validation": {"record_id": replay_run["id"]}, "reanalysis": {"record_id": comparison["id"]},
    }


def test_every_report_type_as_pdf_and_csv(client, report_requests):
    assert {t["kind"] for t in get(client, "/reports/types")} == set(report_requests)
    for kind, body in report_requests.items():
        for format in ("pdf", "csv"):
            report = post(client, "/reports", {"kind": kind, "format": format, **body}, 201)
            content = client.get(f"{API}/reports/{report['id']}/download")
            assert len(content.content) == report["file"]["size_bytes"], kind
            if format == "pdf":
                with fitz.open(stream=content.content) as pdf:
                    words = "".join(page.get_text() for page in pdf)
                assert report["title"][:20] in words and "created" in words, kind
            else:
                rows = list(csv.reader(io.StringIO(content.content.decode("utf-8-sig"))))
                assert len(rows) == report["details"]["main_table_rows"] + 1, kind
                assert not any(c.lstrip().startswith(("=", "+", "@")) for row in rows for c in row), kind
    assert get(client, "/reports", page_size=200)["total"] >= 20


def test_report_contents(client, capture, report_requests):
    def rows(kind):
        report = post(client, "/reports", {"kind": kind, "format": "csv", **report_requests[kind]}, 201)
        return report, list(csv.DictReader(io.StringIO(client.get(f"{API}/reports/{report['id']}/download").content.decode("utf-8-sig"))))

    report, alerts = rows("alerts")
    assert len(alerts) == get(client, "/alerts", capture_id=capture["id"])["total"]
    assert {r["name"] for r in report["details"]["references"]["rules"]} >= {"Many ports v1"}
    _, investigation = rows("investigation")
    assert any(r["Title"] == "'=SUM(1) looks like a scan" for r in investigation)  # Formula text is neutralised.
    assert {"finding", "alert", "evidence", "note", "timeline"} <= {r["Section"] for r in investigation}
    report, flows = rows("capture")
    assert len(flows) == 44 and report["details"]["references"]["sha256"] == capture["file"]["sha256"] and report["details"]["limitations"]

    prediction = get(client, "/detections", capture_id=capture["id"], source="model")["items"][0]["prediction_id"]
    post(client, "/explanations/predictions", {"prediction_id": prediction, "method": "shap"}, 201)
    report = post(client, "/reports", {"kind": "capture", "format": "pdf", "record_id": capture["id"]}, 201)
    with fitz.open(stream=client.get(f"{API}/reports/{report['id']}/download").content) as pdf:
        assert f"Explanation of prediction {prediction}" in "".join(page.get_text() for page in pdf)


def test_report_requests_are_checked(client, capture):
    for body, expected in (
        ({"kind": "capture", "format": "pdf"}, (422, "record_id")),
        ({"kind": "alerts", "format": "pdf", "parameters": {"sql": "1"}}, (422, "unknown_filters")),
        ({"kind": "alerts", "format": "pdf", "parameters": {"time_from": "2026-01-01"}}, (422, "invalid_filter")),
        ({"kind": "model_comparison", "format": "csv", "parameters": {"model_version_ids": ["x", "y"]}}, (422, "invalid_id")),
        ({"kind": "capture", "format": "pdf", "record_id": str(uuid.uuid4())}, (404, "not_found")),
    ):
        assert code(client.post(f"{API}/reports", json=body)) == expected, body
    report = post(client, "/reports", {"kind": "capture", "format": "csv", "record_id": capture["id"]}, 201)
    path = storage.resolve("reports", report["file"]["relative_path"])
    assert path.is_file()
    ok(client.delete(f"{API}/reports/{report['id']}"), 204)
    assert not path.exists()


# ---------------------------------------------------------------- retention (last, because it removes records)

def test_retention_is_off_and_needs_confirmation(client, capture):
    policies = get(client, "/retention/policies")["policies"]
    assert len(policies) == 7 and not any(p["enabled"] for p in policies)
    assert post(client, "/retention/preview")["total"] == 0
    assert code(client.post(f"{API}/retention/runs", json={"confirmation": "0" * 16})) == (409, "nothing_expired")
    usage = get(client, "/retention/usage")
    assert usage["areas"]["pcap"]["files"] >= 1 and usage["database_bytes"] > 0
    assert code(client.put(f"{API}/retention/policies/models", json={"enabled": True, "keep_days": 1})) == (422, "unknown_category")


def test_retention_protects_open_cases_and_archives(client, capture, cases, tmp_path, rules, models):
    path = tmp_path / "old.pcap"
    write_capture(path, scan_packets(START + 50_000, 25))
    old = analysed(client, path)["id"]
    with session_scope() as session:  # TEST FIXTURE: make both captures old.
        session.execute(update(Capture).values(created_at=utcnow() - timedelta(days=40)))
    ok(client.put(f"{API}/retention/policies/captures", json={"enabled": True, "keep_days": 30, "action": "archive"}))
    preview = post(client, "/retention/preview", {"categories": ["captures"]})
    entry = preview["categories"][0]
    assert (entry["expired"], entry["protected"], entry["examples"]) == (1, 1, [old])
    assert code(client.post(f"{API}/retention/runs", json={"categories": ["captures"], "confirmation": "0" * 16})) == (409, "confirmation_mismatch")
    result = post(client, "/retention/runs", {"categories": ["captures"], "confirmation": preview["confirmation"]}, 201)
    assert result["result"]["removed"] == {"captures": 1} and result["result"]["protected"] == {"captures": 1}
    assert client.get(f"{API}/captures/{old}").status_code == 404 and get(client, f"/captures/{capture['id']}")["status"] == "ready"
    archive = gzip.decompress(client.get(f"{API}/retention/runs/{result['id']}/archive").content).decode().splitlines()
    tables = {json.loads(line)["table"] for line in archive}
    assert {"captures", "network_flows", "detection_events", "alerts", "stored_files"} <= tables and len(archive) == result["result"]["archived_records"]
    assert get(client, "/retention/runs")["total"] == 1


def test_decided_alerts_and_reports_expire(client, capture, cases, scan_alert):
    with session_scope() as session:
        group = session.scalar(select(Alert.group_id).where(Alert.status == "new").limit(1))
        total = session.scalar(select(func.count()).select_from(Alert).where(Alert.group_id == group))
        chosen = session.scalar(select(Alert).where(Alert.group_id == group).limit(1))
        chosen_id, detection_id = chosen.id, chosen.detection_id
    post(client, f"/alerts/{chosen_id}/status", {"status": "false_positive", "note": "test"})
    post(client, f"/alerts/{scan_alert['id']}/status", {"status": "resolved", "note": "test"})
    with session_scope() as session:
        session.execute(update(Alert).values(updated_at=utcnow() - timedelta(days=5)))
        session.execute(update(Report).values(created_at=utcnow() - timedelta(days=5)))
    for category in ("decided_alerts", "reports"):
        ok(client.put(f"{API}/retention/policies/{category}", json={"enabled": True, "keep_days": 1, "action": "delete"}))
    preview = post(client, "/retention/preview", {"categories": ["decided_alerts", "reports"]})
    assert {c["category"]: c["protected"] for c in preview["categories"]}["decided_alerts"] >= 1  # linked to an open case
    files = len(list(storage.area_root("reports").iterdir()))
    post(client, "/retention/runs", {"categories": ["decided_alerts", "reports"], "confirmation": preview["confirmation"]}, 201)
    assert get(client, "/reports")["total"] == 0 and files and not list(storage.area_root("reports").iterdir())
    assert client.get(f"{API}/alerts/{chosen_id}").status_code == 404 and client.get(f"{API}/alerts/{scan_alert['id']}").status_code == 200
    with session_scope() as session:
        assert session.get(DetectionEvent, detection_id) is None
        remaining = session.scalar(text("SELECT alert_count FROM alert_groups WHERE id = :g").bindparams(g=group))
        assert (remaining or 0) == total - 1


def test_resolving_the_cases_releases_the_capture(client, capture, cases):
    for kind in ("investigations", "incidents"):
        for item in get(client, f"/{kind}", page_size=200)["items"]:
            if item["status"] not in ("resolved", "closed"):
                post(client, f"/{kind}/{item['id']}/status", {"status": "resolved", "resolution": "done"})
    ok(client.delete(f"{API}/captures/{capture['id']}"), 204)
    detail = get(client, f"/investigations/{cases['investigation']['id']}")
    link = next(x for x in detail["links"] if x["kind"] == "alert")
    assert link["alert_id"] is None and link["snapshot"]["src_ip"] == SCANNER  # The facts survive.
    assert get(client, f"/investigations/{cases['investigation']['id']}/history")["total"] >= 5
    with session_scope() as session:
        assert session.scalar(select(func.count()).select_from(InferenceRun).where(InferenceRun.capture_id == uuid.UUID(capture["id"]))) == 0
    assert threading.active_count() < 50


def test_migration_can_be_reversed(environment):
    """Runs last in this module's own database."""
    from alembic import command
    from alembic.config import Config

    from app.core.config import BACKEND_DIR

    config = Config(BACKEND_DIR / "alembic.ini")
    command.downgrade(config, "0002")
    command.upgrade(config, "head")
    command.check(config)
