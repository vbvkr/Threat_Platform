"""Reading capture files and decoding packet headers.

Scapy reads the container formats and dissects single packets for inspection. Flow extraction
uses the small header decoder below, which is many times faster and never looks at payloads.
Input is untrusted: every length is checked and a malformed packet is counted, not fatal.
"""

import ipaddress
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import AppError

MAGIC = {
    b"\xd4\xc3\xb2\xa1": "pcap", b"\xa1\xb2\xc3\xd4": "pcap",  # microseconds
    b"\x4d\x3c\xb2\xa1": "pcap", b"\xa1\xb2\x3c\x4d": "pcap",  # nanoseconds
    b"\x0a\x0d\x0d\x0a": "pcapng",
}
LINK_TYPES = {0: "BSD loopback", 1: "Ethernet", 12: "Raw IP", 14: "Raw IP", 101: "Raw IP", 108: "OpenBSD loopback",
              113: "Linux cooked", 228: "Raw IPv4", 229: "Raw IPv6", 276: "Linux cooked v2"}
PROTOCOLS = {1: "ICMP", 2: "IGMP", 6: "TCP", 17: "UDP", 41: "IPv6-in-IPv4", 47: "GRE", 50: "ESP", 51: "AH",
             58: "ICMPv6", 89: "OSPF", 132: "SCTP"}
ETHERTYPES = {0x0800: "IPv4", 0x86DD: "IPv6", 0x0806: "ARP", 0x88CC: "LLDP", 0x8863: "PPPoE", 0x8864: "PPPoE"}
TCP_FLAGS = ("FIN", "SYN", "RST", "PSH", "ACK", "URG", "ECE", "CWR")
FIN, SYN, RST, PSH, ACK, URG = 1, 2, 4, 8, 16, 32
_IPV6_EXTENSIONS = {0, 43, 60, 135}


@dataclass(slots=True)
class RawPacket:
    time_us: int
    data: bytes
    link_type: int
    wire_length: int


@dataclass(slots=True)
class Packet:
    time_us: int
    src: str
    dst: str
    protocol: int
    src_port: int | None
    dst_port: int | None
    payload: int  # transport payload according to the IP length, so link padding never counts
    header: int
    flags: int
    ttl: int
    wire_length: int
    payload_offset: int = 0


class Undecodable(Exception):
    """`reason` is a short stable text used as a counter name."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def detect_format(path: Path) -> str:
    with open(path, "rb") as handle:
        head = handle.read(24)
    if not head:
        raise AppError("empty_file", "The file is empty.", 422)
    kind = MAGIC.get(head[:4])
    if kind is None or len(head) < 24:
        raise AppError("invalid_capture", "The file is not a PCAP or PCAPNG capture.", 422)
    return kind


class CaptureFile:
    """Iterates raw packets. `truncated` and `error` describe how reading ended."""

    def __init__(self, path: Path, max_packets: int):
        self.path, self.max_packets = path, max_packets
        self.format = detect_format(path)
        self.size = path.stat().st_size
        self.position = self.packets = 0
        self.truncated, self.limit_reached, self.error = False, False, None

    def __iter__(self) -> Iterator[RawPacket]:
        from scapy.error import Scapy_Exception
        from scapy.utils import RawPcapNgReader, RawPcapReader

        try:
            reader = RawPcapReader(str(self.path))
        except (Scapy_Exception, EOFError, struct.error, ValueError, OverflowError, MemoryError) as exc:
            raise AppError("invalid_capture", f"The capture could not be read: {str(exc)[:200]}", 422) from exc
        with reader:
            while True:
                if self.packets >= self.max_packets:
                    self.limit_reached = True
                    return
                try:
                    data, meta = reader._read_packet()
                except EOFError:
                    self._check_end(reader)
                    return
                except (Scapy_Exception, struct.error, ValueError, KeyError, IndexError, OverflowError) as exc:
                    self.error = f"{type(exc).__name__}: {str(exc)[:200]}"
                    return
                if isinstance(reader, RawPcapNgReader):
                    if meta.tshigh is None:
                        continue  # Simple packet blocks carry no time and cannot belong to a flow.
                    time_us = ((meta.tshigh << 32) + meta.tslow) * 1_000_000 // int(meta.tsresol)
                    link, wire = meta.linktype, meta.wirelen
                else:
                    time_us = meta.sec * 1_000_000 + (meta.usec // 1000 if reader.nano else meta.usec)
                    link, wire = reader.linktype, meta.wirelen
                    self.truncated |= len(data) < min(meta.caplen, 0xFFFF)
                self.packets += 1
                self.position = reader.f.tell()
                yield RawPacket(time_us, data, link, wire or len(data))

    def _check_end(self, reader) -> None:
        """Scapy ends silently on damaged files, so check that the structure reaches the end of the file."""
        if self.format == "pcap":
            self.truncated |= self.size > (self.position or 24)
        else:
            self.truncated = not _pcapng_intact(self.path, self.size)


def _pcapng_intact(path: Path, size: int) -> bool:
    """Walk the block headers: each block's length must lead exactly to the next one."""
    position, order = 0, "<"
    with open(path, "rb") as handle:
        while position < size:
            handle.seek(position)
            head = handle.read(12)
            if len(head) < 12:
                return False
            if head[:4] == b"\x0a\x0d\x0d\x0a":
                order = "<" if head[8:12] == b"\x4d\x3c\x2b\x1a" else ">"
            length = struct.unpack(order + "I", head[4:8])[0]
            if length < 12 or length % 4:
                return False
            position += length
    return position == size


def decode(raw: RawPacket) -> tuple[str, Packet | None]:
    """Return (network protocol name, packet). The packet is None for non-IP traffic."""
    data, link = raw.data, raw.link_type
    try:
        if link == 1:
            kind, offset = struct.unpack_from("!H", data, 12)[0], 14
            while kind in (0x8100, 0x88A8, 0x9100):  # VLAN tags
                kind = struct.unpack_from("!H", data, offset + 2)[0]
                offset += 4
            if kind < 0x0600:
                return "802.3", None
        elif link in (12, 14, 101, 228, 229):
            kind, offset = {4: 0x0800, 6: 0x86DD}.get(data[0] >> 4, 0), 0
        elif link in (0, 108):
            family = struct.unpack_from("<I" if link == 0 else "!I", data, 0)[0]
            kind, offset = 0x0800 if family == 2 else 0x86DD if family in (10, 23, 24, 28, 30) else 0, 4
        elif link == 113:
            kind, offset = struct.unpack_from("!H", data, 14)[0], 16
        elif link == 276:
            kind, offset = struct.unpack_from("!H", data, 0)[0], 20
        else:
            raise Undecodable(f"unsupported link type {link}")
        if kind == 0x0800:
            return "IPv4", _ipv4(raw, data, offset)
        if kind == 0x86DD:
            return "IPv6", _ipv6(raw, data, offset)
        return ETHERTYPES.get(kind, f"ethertype 0x{kind:04x}"), None
    except (struct.error, IndexError, ValueError) as exc:
        raise Undecodable("truncated header") from exc


def _ipv4(raw: RawPacket, data: bytes, offset: int) -> Packet:
    first, _, total, _, fragment, ttl, protocol = struct.unpack_from("!BBHHHBB", data, offset)
    size = (first & 15) * 4
    if first >> 4 != 4 or size < 20:
        raise Undecodable("invalid IPv4 header")
    if total == 0:  # Segmentation offload leaves the length empty.
        total = len(data) - offset
    if total < size:
        raise Undecodable("invalid IPv4 length")
    src, dst = str(ipaddress.IPv4Address(data[offset + 12 : offset + 16])), str(ipaddress.IPv4Address(data[offset + 16 : offset + 20]))
    return _transport(raw, data, offset + size, total - size, src, dst, protocol, ttl, bool(fragment & 0x1FFF))


def _ipv6(raw: RawPacket, data: bytes, offset: int) -> Packet:
    first, length, following, ttl = struct.unpack_from("!IHBB", data, offset)
    if first >> 28 != 6:
        raise Undecodable("invalid IPv6 header")
    src, dst = str(ipaddress.IPv6Address(data[offset + 8 : offset + 24])), str(ipaddress.IPv6Address(data[offset + 24 : offset + 40]))
    offset, fragment = offset + 40, False
    if length == 0:
        length = len(data) - offset
    for _ in range(8):
        if following in _IPV6_EXTENSIONS:
            size = (data[offset + 1] + 1) * 8
        elif following == 44:
            fragment = fragment or bool(struct.unpack_from("!H", data, offset + 2)[0] & 0xFFF8)
            size = 8
        else:
            break
        following, offset, length = data[offset], offset + size, length - size
    if length < 0:
        raise Undecodable("invalid IPv6 length")
    return _transport(raw, data, offset, length, src, dst, following, ttl, fragment)


def _transport(raw, data, offset, length, src, dst, protocol, ttl, later_fragment) -> Packet:
    sport = dport = None
    header = flags = 0
    if not later_fragment and protocol == 6:
        sport, dport, _, _, high, flags = struct.unpack_from("!HHIIBB", data, offset)
        header = (high >> 4) * 4
        if header < 20 or header > length:
            raise Undecodable("invalid TCP header")
    elif not later_fragment and protocol == 17:
        sport, dport = struct.unpack_from("!HH", data, offset)
        header = 8
        if length < 8:
            raise Undecodable("invalid UDP header")
    return Packet(raw.time_us, src, dst, protocol, sport, dport, length - header, header, flags, ttl, raw.wire_length, offset + header)


def dissect(raw: RawPacket) -> dict:
    """Layers of one packet for the packet inspector. Values are returned as short text."""
    from scapy.layers.inet import IP
    from scapy.layers.inet6 import IPv6
    from scapy.layers.l2 import CookedLinux, Ether, Loopback
    from scapy.packet import Raw

    link = raw.link_type
    first = {1: Ether, 113: CookedLinux, 0: Loopback, 108: Loopback}.get(link)
    if first is None:
        first = IPv6 if raw.data[:1] and raw.data[0] >> 4 == 6 else IP
    layers, summary = [], "not decodable"
    try:
        packet = first(raw.data)
        summary = packet.summary()[:300]
        for layer in packet.iterpayloads():
            if isinstance(layer, Raw):
                layers.append({"name": "Payload", "fields": {"bytes": len(layer.load)}})
                break
            layers.append({"name": layer.name, "fields": {
                f.name: repr(layer.getfieldval(f.name))[:200] for f in layer.fields_desc[:40]}})
    except Exception as exc:  # Scapy dissectors raise many types on malformed input.
        layers.append({"name": "Malformed", "fields": {"error": type(exc).__name__}})
    return {"time_us": raw.time_us, "captured_bytes": len(raw.data), "wire_bytes": raw.wire_length,
            "link_type": LINK_TYPES.get(link, str(link)), "summary": summary, "layers": layers}
