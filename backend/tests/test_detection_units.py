"""Conditions, rules, windows, severity policy, host identities and CSV safety, without a database."""

import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest
from fixtures import CLIENT, SERVER, START, packet
from pydantic import TypeAdapter
from sqlalchemy.dialects import postgresql

from app.core.errors import AppError
from app.detection import builtin, policy, rules
from app.detection.conditions import Condition, evaluate, validate
from app.detection.flowframe import FLOW_FIELDS
from app.network.identity import IdentityCollector
from app.network.packets import RawPacket, decode
from app.services import hunting, reports
from app.services.hunting import HuntQuery

CAPTURE = uuid.uuid4()


def frame(rows: list[dict]) -> pd.DataFrame:
    """Flows with sensible defaults; `at` is in seconds."""
    records = []
    for number, row in enumerate(rows, 1):
        at = row.pop("at", 0)
        records.append({
            "id": number, "started_at": pd.Timestamp(START + at, unit="s", tz="UTC"), "ended_at": pd.Timestamp(START + at + 1, unit="s", tz="UTC"),
            "capture_id": CAPTURE, "session_id": None, "src_ip": CLIENT, "dst_ip": SERVER, "src_port": 1000.0, "dst_port": 80.0, "protocol": "TCP",
            "wire_bytes": 100.0, "bwd_packets": 1.0, "tcp_flag:SYN": 1.0, **row})
    return pd.DataFrame(records)


def condition(raw):
    return TypeAdapter(Condition).validate_python(raw)


def window(**values):
    return rules.parse({"kind": "window", "group_by": ["src_ip"], "window_seconds": 60, "conditions": [{"metric": "count", "value": 3}], **values})


def test_missing_values_are_unknown_and_never_match():
    data = frame([{"dst_port": 22.0}, {"dst_port": np.nan, "protocol": "ICMP"}, {"dst_port": 80.0}])
    for raw, expected in (
        ({"field": "dst_port", "op": "eq", "value": 22}, [True, False, False]),
        ({"not": {"field": "dst_port", "op": "eq", "value": 22}}, [False, False, True]),
        ({"field": "dst_port", "op": "ne", "value": 22}, [False, False, True]),
        ({"field": "dst_port", "op": "is_missing"}, [False, True, False]),
        ({"any": [{"field": "dst_port", "op": "eq", "value": 22}, {"field": "protocol", "op": "eq", "value": "ICMP"}]}, [True, True, False]),
    ):
        true, unknown = evaluate(condition(raw), data, FLOW_FIELDS)
        assert true.tolist() == expected, raw
        assert not (true & unknown).any()
    _, unknown = evaluate(condition({"field": "dst_port", "op": "gt", "value": 1}), data, FLOW_FIELDS)
    assert unknown.tolist() == [False, True, False]


def test_flow_rule_fields_and_evidence():
    rule = rules.parse({"kind": "flow", "match": {"all": [
        {"field": "dst_ip", "op": "in_subnet", "value": "198.51.100.0/24"}, {"field": "dst_port", "op": "between", "value": [20, 25]},
        {"field": "protocol", "op": "in", "value": ["TCP", "UDP"]}]}})
    data = frame([{"dst_port": 22.0}, {"dst_port": 22.0, "dst_ip": "10.0.0.1"}, {"dst_port": 80.0}])
    true, unknown = rules.match_flows(rule, data)
    assert true.tolist() == [True, False, False] and not unknown.any()
    assert rules.flow_evidence(rule, data.iloc[0]) == {"dst_ip": SERVER, "dst_port": 22, "protocol": "TCP"}


@pytest.mark.parametrize("raw", [
    {"kind": "flow", "match": {"field": "__class__", "op": "eq", "value": 1}},
    {"kind": "flow", "match": {"field": "dst_port; DROP TABLE alerts", "op": "eq", "value": 1}},
    {"kind": "flow", "match": {"field": "dst_port", "op": "exec", "value": "1"}},
    {"kind": "flow", "match": {"field": "dst_port", "op": "eq", "value": "22 OR 1=1"}},
    {"kind": "flow", "match": {"field": "src_ip", "op": "in_subnet", "value": "not a network"}},
    {"kind": "flow", "match": {"field": "dst_port", "op": "eq", "value": float("nan")}},
    {"kind": "flow", "match": {"all": []}}, {"kind": "script", "code": "print(1)"},
    {"kind": "flow", "match": {"field": "dst_port", "op": "eq", "value": 1}, "extra": 1},
    {"kind": "window", "group_by": ["src_ip"], "window_seconds": 60, "conditions": [{"metric": "distinct", "field": "features", "value": 3}]},
    {"kind": "window", "group_by": ["host", "src_ip"], "window_seconds": 60, "conditions": [{"metric": "count", "value": 3}]},
    {"kind": "window", "group_by": ["src_ip"], "window_seconds": 60, "step_seconds": 7, "conditions": [{"metric": "count", "value": 3}]},
])
def test_invalid_definitions_are_refused(raw):
    with pytest.raises(AppError) as error:
        rules.parse(raw)
    assert error.value.status == 422


def test_depth_and_size_limits():
    deep = {"field": "dst_port", "op": "eq", "value": 1}
    for _ in range(8):
        deep = {"not": deep}
    with pytest.raises(AppError):
        validate(condition(deep), FLOW_FIELDS)
    with pytest.raises(AppError):
        rules.parse({"kind": "flow", "match": {"field": "dst_port", "op": "in", "value": list(range(501))}})


def test_windows_are_aligned_and_repeatable():
    start = -(START % 60)  # the first second of a UTC minute
    data = frame([{"at": start + s} for s in (1, 2, 59, 60, 61)])
    matches, unknown = rules.match_windows(window(), data)
    assert unknown == 0 and [(m["flows"], m["flow_ids"], m["window_start"] % 60) for m in matches] == [(3, [1, 2, 3], 0)]
    # Another order, as in live processing, gives the same windows.
    again, _ = rules.match_windows(window(), data.iloc[::-1].reset_index(drop=True))
    assert again == matches
    # Overlapping windows also see activity that crosses the border.
    crossing, _ = rules.match_windows(window(step_seconds=30, conditions=[{"metric": "count", "value": 3}]), frame([{"at": start + s} for s in (58, 59, 61)]))
    assert [m["window_start"] - (START + start) for m in crossing] == [30]


def test_window_metrics_filters_and_groups():
    data = frame([{"dst_port": float(p), "wire_bytes": 50.0} for p in (1, 2, 3, 3)] + [{"src_ip": SERVER, "dst_ip": CLIENT, "dst_port": np.nan}])
    distinct, unknown = rules.match_windows(window(conditions=[{"metric": "distinct", "field": "dst_port", "value": 3}, {"metric": "sum", "field": "wire_bytes", "value": 200}]), data)
    assert [m["value"] for m in distinct[0]["measured"]] == [3, 200] and distinct[0]["group"] == {"src_ip": CLIENT}
    filtered, unknown = rules.match_windows(window(filter={"field": "dst_port", "op": "eq", "value": 3}, conditions=[{"metric": "count", "value": 2}]), data)
    assert filtered[0]["flows"] == 2 and unknown == 1  # The flow without a port is undetermined.
    hosts, _ = rules.match_windows(window(group_by=["host"], conditions=[{"metric": "count", "value": 5}]), data)
    assert {m["group"]["host"] for m in hosts} == {CLIENT, SERVER}


def test_contexts_are_never_added_up():
    data = frame([{"at": i / 10} for i in range(4)])
    data.loc[2:, "capture_id"] = uuid.uuid4()
    assert rules.match_windows(window(), data)[0] == []


def test_builtin_checks():
    scan = frame([{"dst_port": float(p), "at": p / 100, "bwd_packets": 0.0} for p in range(1, 41)])
    assert {b.name for b, _ in builtin.window_matches(scan)} == {"port-fan-out", "unanswered-connections"}
    sweep = frame([{"dst_ip": f"10.0.0.{i}", "at": i / 100} for i in range(1, 41)])
    assert {b.name for b, _ in builtin.window_matches(sweep)} == {"host-fan-out"}
    assert list(builtin.window_matches(frame([{"dst_port": float(p)} for p in range(20)]))) == []
    beacon = frame([{"at": 30 * i} for i in range(12)])
    assert builtin.regular_contacts(beacon)[0]["measured"][1]["value"] == 30
    assert builtin.regular_contacts(frame([{"at": 30 * i + (i % 3) * 9} for i in range(12)])) == []
    volume = frame([{"at": 60 * i, "wire_bytes": 5000.0 if i == 7 else 100.0} for i in range(12)])
    assert [p["flow_ids"] for p in builtin.volume_peaks(volume)] == [[8]]


def test_severity_policy():
    assert policy.model_severity("DDoS", 0.9)[0] == "high" and policy.model_severity("DoS-Hulk", 0.9)[0] == "high"
    lowered, reason = policy.model_severity("DDoS", 0.6)
    assert lowered == "medium" and "below" in reason
    assert policy.model_severity("Portscan", 0.5)[0] == "low"
    assert not policy.creates_alert("info") and policy.highest("low", "high", "medium") == "high"


def collect(frames, network_of=None) -> dict:
    collector = IdentityCollector()
    for f in frames:
        raw = RawPacket(int(f.time * 1e6), bytes(f), 1, len(f))
        network, decoded = decode(raw)
        collector.observe(raw, network, decoded)
    return {k: v.count for k, v in collector.take().items()}


def test_identities_come_only_from_packets():
    from scapy.layers.dns import DNS, DNSQR, DNSRR
    from scapy.layers.inet import IP, UDP
    from scapy.layers.l2 import ARP, Ether

    arp = Ether(src="02:00:00:00:00:07", dst="ff:ff:ff:ff:ff:ff") / ARP(op=1, hwsrc="02:00:00:00:00:07", psrc="192.0.2.7", pdst="192.0.2.1")
    answer = Ether(src="02:00:00:00:00:02", dst="02:00:00:00:00:01") / IP(src="192.0.2.53", dst=CLIENT) / UDP(sport=53, dport=5000) / DNS(
        qr=1, qd=DNSQR(qname="www.example.com"), an=DNSRR(rrname="www.example.com", type="A", rdata=SERVER))
    broken = Ether(src="02:00:00:00:00:02", dst="02:00:00:00:00:01") / IP(src="192.0.2.53", dst=CLIENT) / UDP(sport=53, dport=5000) / b"\xff\x01\x80"
    for number, f in enumerate((arp, answer, broken)):
        f.time = START + number
    seen = collect([packet(START, CLIENT, SERVER, 1, 2), arp, answer, broken])
    assert seen[("192.0.2.7", "mac", "02:00:00:00:00:07", "arp")] == 1
    assert seen[(SERVER, "hostname", "www.example.com", "dns")] == 1
    assert seen[(CLIENT, "mac", "02:00:00:00:00:01", "ethernet")] == 1
    assert not any(ip == "ff:ff:ff:ff:ff:ff" or value == "ff:ff:ff:ff:ff:ff" for ip, _, value, _ in seen)


def test_hunting_values_are_bound_parameters():
    evil = "x' OR 1=1; DROP TABLE alerts; --"
    query = HuntQuery.model_validate({"entity": "alerts", "where": {"any": [{"field": "title", "op": "contains", "value": evil}, {"field": "ip", "op": "eq", "value": CLIENT}]}})
    compiled = hunting.statement(query).compile(dialect=postgresql.dialect())
    assert "DROP TABLE" not in str(compiled) and any("DROP TABLE" in str(v) for v in compiled.params.values())
    with pytest.raises(AppError):
        hunting.statement(HuntQuery.model_validate({"entity": "flows", "where": {"field": "pg_sleep(10)", "op": "eq", "value": 1}}))
    with pytest.raises(AppError):
        hunting.ordering(HuntQuery(entity="flows", sort="id; DROP TABLE alerts"))


def test_csv_cells_cannot_become_formulas():
    for text in ("=1+1", "+1", "-cmd", "@SUM(A1)", "\t=1", "  =HYPERLINK(1)", "\r=1", "\n=1"):
        assert reports.safe_cell(text) == f"'{text}"
    assert reports.safe_cell(-5.5) == -5.5 and reports.safe_cell(None) is None and reports.safe_cell("plain") == "plain"
    content = reports.csv_bytes(["=a", "b"], [["=cmd|' /C calc'!A0", 1], ["a,b\"c", datetime(2026, 1, 1, tzinfo=timezone.utc)]]).decode("utf-8-sig")
    assert content.splitlines()[0] == "'=a,b" and content.splitlines()[1].startswith("'=cmd") and '"a,b""c"' in content
