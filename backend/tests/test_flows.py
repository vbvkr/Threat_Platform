"""Packet decoding, flow extraction and feature calculation on captures with known content."""

import statistics
import struct

import numpy as np
import pandas as pd
import pytest
from fixtures import CLIENT, SERVER, START, example_packets, packet, write_capture

from app.core.errors import AppError
from app.ml.features import CAPTURE_FEATURES, harmonise_padding
from app.network.flows import CAPTURE_END, FlowTable
from app.network.packets import CaptureFile, RawPacket, Undecodable, decode


def flows_of(path, **table):
    flows, tracker = [], FlowTable(table.get("max_flows", 1000), table.get("idle"))
    for raw in CaptureFile(path, 100_000):
        _, item = decode(raw)
        if item:
            flows += tracker.add(item)
    return flows + tracker.close(CAPTURE_END)


def capture(tmp_path, packets, pcapng=False):
    path = tmp_path / ("x.pcapng" if pcapng else "x.pcap")
    write_capture(path, packets, pcapng)
    return path


@pytest.mark.parametrize("pcapng", [False, True])
def test_known_tcp_flow(tmp_path, pcapng):
    flow = next(f for f in flows_of(capture(tmp_path, example_packets(), pcapng)) if f.protocol == 6)
    assert (flow.src, flow.dst, flow.src_port, flow.dst_port) == (CLIENT, SERVER, 40000, 80)
    assert flow.termination == "fin" and flow.not_scored_reason is None
    # Expected values are computed here from the packet list, independently of the extractor.
    sizes = [(True, 0), (False, 0), (True, 0), (True, 100), (False, 1400), (False, 600), (True, 0), (True, 0)]
    times = [0, 10_000, 20_000, 30_000, 50_000, 60_000, 100_000, 400_000]
    fwd, bwd = [s for out, s in sizes if out], [s for out, s in sizes if not out]
    fwd_gaps = np.diff([t for t, (out, _) in zip(times, sizes) if out])
    bwd_gaps = np.diff([t for t, (out, _) in zip(times, sizes) if not out])
    quirk = [sizes[0][1], *[s for _, s in sizes]]
    expected = {
        "Flow Duration": 400_000, "Total Fwd Packets": 5, "Total Backward Packets": 3,
        "Fwd Packets Length Total": 100, "Bwd Packets Length Total": 2000,
        "Fwd Packet Length Max": 100, "Fwd Packet Length Mean": 20, "Fwd Packet Length Std": statistics.stdev(fwd),
        "Bwd Packet Length Max": 1400, "Bwd Packet Length Mean": 2000 / 3, "Bwd Packet Length Std": statistics.stdev(bwd),
        "Flow Bytes/s": 2100 / 0.4, "Flow Packets/s": 20, "Fwd Packets/s": 12.5, "Bwd Packets/s": 7.5,
        "Flow IAT Mean": 400_000 / 7, "Flow IAT Std": statistics.stdev(np.diff(times).tolist()), "Flow IAT Max": 300_000, "Flow IAT Min": 10_000,
        "Fwd IAT Total": 400_000, "Fwd IAT Mean": 100_000, "Fwd IAT Std": statistics.stdev(fwd_gaps.tolist()),
        "Fwd IAT Max": 300_000, "Fwd IAT Min": 10_000,
        "Bwd IAT Total": 50_000, "Bwd IAT Mean": 25_000, "Bwd IAT Std": statistics.stdev(bwd_gaps.tolist()),
        "Bwd IAT Max": 40_000, "Bwd IAT Min": 10_000,
        "Packet Length Max": 1400, "Packet Length Mean": statistics.mean(quirk), "Packet Length Std": statistics.stdev(quirk),
        "Packet Length Variance": statistics.variance(quirk), "Avg Packet Size": sum(quirk) / 8,
        "Subflow Bwd Bytes": 2000, "Fwd Act Data Packets": 1,
    }
    assert set(expected) == set(CAPTURE_FEATURES) == set(flow.features())
    assert flow.features() == pytest.approx(expected)


def test_first_packet_quirks_on_udp(tmp_path):
    flow = next(f for f in flows_of(capture(tmp_path, example_packets())) if f.protocol == 17 and f.src_port == 5000)
    features = flow.features()
    assert features["Packet Length Mean"] == pytest.approx((40 + 40 + 120) / 3)
    assert features["Avg Packet Size"] == pytest.approx(200 / 2)
    assert features["Fwd Act Data Packets"] == 0


def test_flows_outside_the_training_population_are_not_scored(tmp_path):
    reasons = {(f.protocol_name, f.src_port): f.not_scored_reason for f in flows_of(capture(tmp_path, example_packets()))}
    assert reasons[("UDP", 5001)] == "single_packet"
    assert reasons[("ICMP", None)] == "protocol_not_in_training_data"


def test_ethernet_padding_is_not_payload(tmp_path):
    frames = [packet(START + i / 10, CLIENT, SERVER, 1, 2) for i in range(3)]
    assert all(len(f) == 60 for f in frames)
    assert flows_of(capture(tmp_path, frames))[0].features()["Packet Length Max"] == 0


def test_training_rows_with_padding_are_harmonised():
    frame = pd.DataFrame({"Packet Length Max": [6.0, 7.0], "Fwd Packet Length Max": [6.0, 7.0], "Flow Duration": [5.0, 5.0]})
    result = harmonise_padding(frame)
    assert result["Fwd Packet Length Max"].tolist() == [0, 7] and result["Flow Duration"].tolist() == [5, 5]
    assert frame["Packet Length Max"].tolist() == [6, 7]


def test_flow_is_split_after_120_seconds_and_keeps_its_direction(tmp_path):
    frames = [packet(START, CLIENT, SERVER, 1, 2, 10), packet(START + 120, SERVER, CLIENT, 2, 1, 10),
              packet(START + 120.5, SERVER, CLIENT, 2, 1, 10), packet(START + 121, CLIENT, SERVER, 1, 2, 10)]
    first, second = flows_of(capture(tmp_path, frames))
    assert (first.termination, first.duration) == ("active_timeout", 120_000_000)
    assert (second.src, second.sizes[True].n, second.sizes[False].n) == (CLIENT, 1, 1)


def test_fin_ends_a_flow_and_later_packets_open_another(tmp_path):
    frames = [packet(START, CLIENT, SERVER, 1, 2), packet(START + 1, CLIENT, SERVER, 1, 2, flags="FA"),
              packet(START + 1.1, SERVER, CLIENT, 2, 1, flags="FA"), packet(START + 1.2, CLIENT, SERVER, 1, 2)]
    first, second = flows_of(capture(tmp_path, frames))
    assert (first.packets, first.termination) == (2, "fin")
    assert (second.src, second.packets, second.termination) == (SERVER, 2, CAPTURE_END)


def test_early_idle_timeout_marks_flows_incomplete():
    table = FlowTable(10, idle_timeout_us=30_000_000)
    for second in (0, 1):
        table.add(decode(RawPacket(second * 1_000_000, bytes(packet(0, CLIENT, SERVER, 1, 2)), 1, 60))[1])
    assert table.expire(20_000_000) == []
    flow = table.expire(32_000_000)[0]
    assert (flow.termination, flow.not_scored_reason) == ("idle_timeout", "incomplete_flow")


def test_flow_table_is_bounded():
    table = FlowTable(5)
    for port in range(50):
        table.add(decode(RawPacket(port, bytes(packet(0, CLIENT, SERVER, port + 1, 80)), 1, 60))[1])
    assert (len(table.active), table.evicted) == (5, 45)


def test_ipv6_vlan_and_fragments():
    from scapy.layers.inet import IP, TCP, UDP
    from scapy.layers.inet6 import IPv6
    from scapy.layers.l2 import ARP, Dot1Q, Ether
    from scapy.packet import Raw

    link = {"src": "02:00:00:00:00:01", "dst": "02:00:00:00:00:02"}

    def read(frame):
        return decode(RawPacket(1, bytes(frame), 1, len(frame)))

    name, item = read(Ether(**link) / Dot1Q(vlan=5) / IPv6(src="2001:db8::1", dst="2001:db8::2") / UDP(sport=1, dport=2) / Raw(b"abc"))
    assert (name, item.src, item.protocol, item.payload, item.dst_port) == ("IPv6", "2001:db8::1", 17, 3, 2)
    assert read(Ether(**link) / ARP()) == ("ARP", None)
    _, fragment = read(Ether(**link) / IP(frag=100, proto=6) / Raw(b"12345678"))
    assert fragment.src_port is None
    _, options = read(Ether(**link) / IP() / TCP(options=[("MSS", 1460)]) / Raw(b"hi"))
    assert (options.header, options.payload) == (24, 2)


def test_malformed_packets_are_rejected_not_fatal():
    good = bytes(packet(0, CLIENT, SERVER, 1, 2, 10))
    for size in range(len(good)):
        for link in (0, 1, 101, 113, 276, 999):
            try:
                decode(RawPacket(1, good[:size], link, size))
            except Undecodable:
                pass
    rng = np.random.default_rng(0)
    for _ in range(3000):
        noise = bytearray(good)
        for position in rng.integers(12, len(noise), 4):
            noise[position] = rng.integers(0, 256)
        try:
            _, item = decode(RawPacket(1, bytes(noise), 1, len(noise)))
            assert item is None or item.payload >= 0
        except Undecodable:
            pass


@pytest.mark.parametrize(("content", "code"), [(b"", "empty_file"), (b"not a capture, only text....", "invalid_capture"), (b"\xd4\xc3\xb2\xa1", "invalid_capture")])
def test_invalid_files(tmp_path, content, code):
    path = tmp_path / "bad.pcap"
    path.write_bytes(content)
    with pytest.raises(AppError) as error:
        list(CaptureFile(path, 10))
    assert error.value.code == code


@pytest.mark.parametrize("pcapng", [False, True])
def test_truncation_and_limits_are_reported(tmp_path, pcapng):
    path = capture(tmp_path, example_packets(), pcapng)
    whole = CaptureFile(path, 100)
    assert (len(list(whole)), whole.truncated, whole.limit_reached) == (13, False, False)
    limited = CaptureFile(path, 5)
    assert (len(list(limited)), limited.limit_reached) == (5, True)
    path.write_bytes(path.read_bytes()[:-7])
    cut = CaptureFile(path, 100)
    list(cut)
    assert cut.truncated


def test_nanosecond_files(tmp_path):
    frame = bytes(packet(0, CLIENT, SERVER, 1, 2))
    path = tmp_path / "nano.pcap"
    header = struct.pack("<IHHIIII", 0xA1B23C4D, 2, 4, 0, 0, 65535, 1)
    path.write_bytes(header + struct.pack("<IIII", 5, 123_456_789, len(frame), len(frame)) + frame)
    assert next(iter(CaptureFile(path, 1))).time_us == 5_123_456
