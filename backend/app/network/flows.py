"""Bidirectional flows with CICFlowMeter semantics.

Confirmed against CIC-IDS-Collection by app.ml.features.measure_evidence:
  - direction follows the sender of the first packet,
  - sizes are transport payload, spreads are sample standard deviations,
  - the first packet counts twice in the overall length statistics,
  - a flow lasts at most 120 seconds and has at least two packets.
Taken from CICFlowMeter's published source and not testable from the dataset rows:
  - a packet more than 120 s after the first starts a new flow that keeps the direction,
  - the first FIN ends a TCP flow; later packets form a new flow.
"""

import math
from collections import OrderedDict
from dataclasses import dataclass, field

from app.ml.features import ACTIVE_TIMEOUT_US
from app.network.packets import ACK, FIN, PROTOCOLS, RST, SYN, TCP_FLAGS, Packet

FIN_SEEN, TIMEOUT, CAPTURE_END = "fin", "active_timeout", "end_of_capture"
IDLE, STOPPED, EVICTED = "idle_timeout", "monitoring_stopped", "evicted"
# Endings that give a flow the same content CICFlowMeter would export.
COMPLETE = {FIN_SEEN, TIMEOUT, CAPTURE_END}
PORT_HINTS = {20: "FTP data", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 67: "DHCP", 68: "DHCP",
              80: "HTTP", 110: "POP3", 123: "NTP", 137: "NetBIOS", 138: "NetBIOS", 139: "NetBIOS", 143: "IMAP",
              161: "SNMP", 389: "LDAP", 443: "HTTPS", 445: "SMB", 853: "DNS over TLS", 1433: "MSSQL", 1900: "SSDP",
              3306: "MySQL", 3389: "RDP", 5353: "mDNS", 5432: "PostgreSQL", 8080: "HTTP alternative"}


class Stats:
    """Running count, sum, extremes and sample deviation (Welford), so packets are never stored."""

    __slots__ = ("n", "total", "low", "high", "mean", "m2")

    def __init__(self):
        self.n, self.total, self.low, self.high, self.mean, self.m2 = 0, 0, 0, 0, 0.0, 0.0

    def add(self, value: int) -> None:
        self.n += 1
        self.total += value
        if self.n == 1:
            self.low = self.high = value
        else:
            self.low, self.high = min(self.low, value), max(self.high, value)
        delta = value - self.mean
        self.mean += delta / self.n
        self.m2 += delta * (value - self.mean)

    @property
    def std(self) -> float:
        return math.sqrt(max(0.0, self.m2) / (self.n - 1)) if self.n > 1 else 0.0

    @property
    def average(self) -> float:
        return self.total / self.n if self.n else 0.0


@dataclass(slots=True)
class Flow:
    src: str
    dst: str
    src_port: int | None
    dst_port: int | None
    protocol: int
    start: int
    last: int
    last_seen: dict = field(default_factory=lambda: {True: None, False: None})
    sizes: dict = field(default_factory=lambda: {True: Stats(), False: Stats()})
    gaps: dict = field(default_factory=lambda: {True: Stats(), False: Stats()})
    all_sizes: Stats = field(default_factory=Stats)
    all_gaps: Stats = field(default_factory=Stats)
    data_packets: int = 0
    wire_bytes: int = 0
    flags: list = field(default_factory=lambda: [0] * 8)
    ttl: list = field(default_factory=lambda: [255, 0])
    termination: str | None = None

    def add(self, packet: Packet) -> None:
        forward = packet.src == self.src and packet.src_port == self.src_port
        first = self.all_sizes.n == 0
        self.all_sizes.add(packet.payload)
        if first:
            self.all_sizes.add(packet.payload)  # Confirmed quirk: the first packet counts twice.
        else:
            self.all_gaps.add(packet.time_us - self.last)
            if forward and packet.payload > 0:
                self.data_packets += 1  # Confirmed quirk: the first packet is never counted.
        self.sizes[forward].add(packet.payload)
        if self.last_seen[forward] is not None:
            self.gaps[forward].add(packet.time_us - self.last_seen[forward])
        self.last_seen[forward] = self.last = packet.time_us
        self.wire_bytes += packet.wire_length
        for bit in range(8):
            if packet.flags >> bit & 1:
                self.flags[bit] += 1
        self.ttl = [min(self.ttl[0], packet.ttl), max(self.ttl[1], packet.ttl)]

    @property
    def packets(self) -> int:
        return self.sizes[True].n + self.sizes[False].n

    @property
    def duration(self) -> int:
        return self.last - self.start

    @property
    def protocol_name(self) -> str:
        return PROTOCOLS.get(self.protocol, f"IP {self.protocol}")

    @property
    def not_scored_reason(self) -> str | None:
        """Why this flow must not be given to a model trained on completed CICFlowMeter flows."""
        if self.protocol not in (6, 17):
            return "protocol_not_in_training_data"
        if self.src_port is None:
            return "fragment_without_ports"
        if self.packets < 2:
            return "single_packet"
        if self.duration < 1:
            return "zero_duration"
        if self.termination not in COMPLETE:
            return "incomplete_flow"
        return None

    def features(self) -> dict[str, float]:
        """The capture feature set, with the dataset's names and units (bytes, packets, microseconds)."""
        fwd, bwd, every = self.sizes[True], self.sizes[False], self.all_sizes
        payload, count, seconds = fwd.total + bwd.total, self.packets, self.duration / 1e6
        rate = lambda v: v / seconds if seconds > 0 else None  # noqa: E731
        result = {
            "Flow Duration": self.duration,
            "Total Fwd Packets": fwd.n, "Total Backward Packets": bwd.n,
            "Fwd Packets Length Total": fwd.total, "Bwd Packets Length Total": bwd.total,
            "Flow Bytes/s": rate(payload), "Flow Packets/s": rate(count),
            "Fwd Packets/s": rate(fwd.n), "Bwd Packets/s": rate(bwd.n),
            "Packet Length Max": every.high, "Packet Length Mean": every.average,
            "Packet Length Std": every.std, "Packet Length Variance": every.std**2,
            "Avg Packet Size": every.total / count, "Subflow Bwd Bytes": bwd.total,
            "Fwd Act Data Packets": self.data_packets,
        }
        for side, stats in (("Fwd", fwd), ("Bwd", bwd)):
            result |= {f"{side} Packet Length Max": stats.high, f"{side} Packet Length Mean": stats.average,
                       f"{side} Packet Length Std": stats.std}
        for side, stats in (("Flow", self.all_gaps), ("Fwd", self.gaps[True]), ("Bwd", self.gaps[False])):
            result |= {f"{side} IAT Mean": stats.average, f"{side} IAT Std": stats.std,
                       f"{side} IAT Max": stats.high, f"{side} IAT Min": stats.low}
        result["Fwd IAT Total"], result["Bwd IAT Total"] = self.gaps[True].total, self.gaps[False].total
        return {k: None if v is None else float(v) for k, v in result.items()}

    def observations(self) -> dict:
        """Facts that are visible in the packets but are not model inputs."""
        hint = PORT_HINTS.get(self.dst_port) or PORT_HINTS.get(self.src_port)
        result = {"ttl_min": self.ttl[0], "ttl_max": self.ttl[1], "service_hint_from_port": hint}
        if self.protocol == 6:
            counts = dict(zip(TCP_FLAGS, self.flags))
            result["tcp_flags"] = {k: v for k, v in counts.items() if v}
            result["tcp_state_hint"] = (
                "reset" if self.flags[2] else "closed" if self.flags[0] else
                "no reply to SYN" if self.flags[1] and not self.sizes[False].n else
                "open" if self.flags[4] else "unknown")
        return result


class FlowTable:
    """Tracks active flows with a fixed upper limit on memory."""

    def __init__(self, max_flows: int, idle_timeout_us: int | None = None):
        self.max_flows, self.idle_timeout = max_flows, idle_timeout_us
        self.active: OrderedDict[tuple, Flow] = OrderedDict()  # ordered by last packet
        self.evicted = 0

    @staticmethod
    def key(packet: Packet) -> tuple:
        a, b = (packet.src, packet.src_port or 0), (packet.dst, packet.dst_port or 0)
        return (min(a, b), max(a, b), packet.protocol)

    def add(self, packet: Packet) -> list[Flow]:
        """Process one packet and return the flows it finished."""
        key, finished = self.key(packet), []
        flow = self.active.get(key)
        if flow is not None and packet.time_us - flow.start > ACTIVE_TIMEOUT_US:
            finished.append(self._finish(key, TIMEOUT))
            flow = self._open(key, packet, flow)
        elif flow is None:
            if len(self.active) >= self.max_flows:
                self.evicted += 1
                finished.append(self._finish(next(iter(self.active)), EVICTED))
            flow = self._open(key, packet, None)
        flow.add(packet)
        self.active.move_to_end(key)
        if packet.protocol == 6 and packet.flags & FIN and flow.packets > 1:
            finished.append(self._finish(key, FIN_SEEN))
        return finished

    def _open(self, key: tuple, packet: Packet, previous: Flow | None) -> Flow:
        ends = (previous.src, previous.dst, previous.src_port, previous.dst_port) if previous else (
            packet.src, packet.dst, packet.src_port, packet.dst_port)
        self.active[key] = flow = Flow(*ends, packet.protocol, packet.time_us, packet.time_us)
        return flow

    def _finish(self, key: tuple, reason: str) -> Flow:
        flow = self.active.pop(key)
        flow.termination = reason
        return flow

    def expire(self, now_us: int) -> list[Flow]:
        """Close flows that can no longer change, for example during a quiet period.

        Once 120 s have passed since the first packet, any later packet belongs to a new flow,
        so the flow is final. A shorter idle timeout closes it early and marks it incomplete.
        """
        finished = []
        for key, flow in list(self.active.items()):
            if now_us - flow.start > ACTIVE_TIMEOUT_US:
                finished.append(self._finish(key, TIMEOUT))
            elif self.idle_timeout and now_us - flow.last > self.idle_timeout:
                finished.append(self._finish(key, IDLE))
        return finished

    def close(self, reason: str) -> list[Flow]:
        return [self._finish(key, reason) for key in list(self.active)]


__all__ = ["ACK", "COMPLETE", "Flow", "FlowTable", "RST", "SYN", "Stats"]
