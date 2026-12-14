"""Passive host identities: MAC addresses and names that packets state themselves.

Nothing is looked up or guessed. A MAC address seen with a remote address usually belongs to the local
router; the API reports how many addresses share a MAC so that this is visible.
"""

import ipaddress
import struct
from dataclasses import dataclass

from app.network.packets import Packet, RawPacket

MAX_IDENTITIES, MAX_NAME_PACKETS = 20_000, 50_000
DNS_PORTS, DHCP_PORTS = {53, 5353}, {67, 68}


@dataclass(slots=True)
class Observation:
    first: int
    last: int
    count: int = 1


def _usable(ip: str) -> bool:
    address = ipaddress.ip_address(ip)
    return not (address.is_multicast or address.is_unspecified or ip == "255.255.255.255")


def _mac(data: bytes) -> str | None:
    """Text form of a unicast address; broadcast, multicast and empty addresses name no host."""
    return None if len(data) != 6 or data[0] & 1 or not any(data) else ":".join(f"{b:02x}" for b in data)


def _clean(name: bytes | str) -> str | None:
    text = name.decode("ascii", "replace") if isinstance(name, bytes) else name
    text = text.rstrip(".").lower()
    return text if 0 < len(text) <= 253 and all(c.isalnum() or c in "-_." for c in text) and text.isascii() else None


class IdentityCollector:
    """Collects (address, kind, value, source) with a fixed upper limit."""

    def __init__(self):
        self.seen: dict[tuple[str, str, str, str], Observation] = {}
        self.name_packets = self.ignored = 0

    def _add(self, time_us: int, ip: str, kind: str, value: str | None, source: str) -> None:
        if value is None or not _usable(ip):
            return
        key = (ip, kind, value, source)
        if existing := self.seen.get(key):
            existing.first, existing.last = min(existing.first, time_us), max(existing.last, time_us)
            existing.count += 1
        elif len(self.seen) < MAX_IDENTITIES:
            self.seen[key] = Observation(time_us, time_us)
        else:
            self.ignored += 1

    def observe(self, raw: RawPacket, network: str, packet: Packet | None) -> None:
        if raw.link_type == 1:
            if network == "ARP":
                return self._arp(raw)
            if packet is not None:
                self._add(raw.time_us, packet.src, "mac", _mac(raw.data[6:12]), "ethernet")
        if packet is None or packet.protocol != 17 or self.name_packets >= MAX_NAME_PACKETS:
            return
        if packet.src_port in DNS_PORTS or (packet.src_port in DHCP_PORTS and packet.dst_port in DHCP_PORTS):
            self.name_packets += 1
            payload = raw.data[packet.payload_offset : packet.payload_offset + packet.payload]
            try:
                self._dns(raw.time_us, packet, payload) if packet.src_port in DNS_PORTS else self._dhcp(raw.time_us, payload)
            except Exception:  # Untrusted input; a message that cannot be parsed names nobody.
                self.ignored += 1

    def _arp(self, raw: RawPacket) -> None:
        offset, kind = 14, struct.unpack_from("!H", raw.data, 12)[0]
        while kind in (0x8100, 0x88A8, 0x9100):
            kind = struct.unpack_from("!H", raw.data, offset + 2)[0]
            offset += 4
        body = raw.data[offset : offset + 28]
        if len(body) < 28 or body[:6] != b"\x00\x01\x08\x00\x06\x04":
            return
        self._add(raw.time_us, str(ipaddress.IPv4Address(body[14:18])), "mac", _mac(body[8:14]), "arp")

    def _dns(self, time_us: int, packet: Packet, payload: bytes) -> None:
        from scapy.layers.dns import DNS

        message = DNS(payload)
        if not message.qr:
            return
        source = "mdns" if packet.src_port == 5353 else "dns"
        for record in [*(message.an or []), *(message.ar or [])][:100]:
            if getattr(record, "type", None) in (1, 28):
                name = _clean(record.rrname)
                # An mDNS ".local" name is announced by the host; a DNS name only resolves to the address.
                self._add(time_us, str(ipaddress.ip_address(str(record.rdata))), "hostname", name, source)

    def _dhcp(self, time_us: int, payload: bytes) -> None:
        from scapy.layers.dhcp import BOOTP, DHCP

        message = BOOTP(payload)
        if DHCP not in message or message.op != 1:
            return
        options = {o[0]: o[1] for o in message[DHCP].options if isinstance(o, tuple) and len(o) > 1}
        address = options.get("requested_addr") or (message.ciaddr if message.ciaddr != "0.0.0.0" else None)
        if address:
            self._add(time_us, str(address), "hostname", _clean(options.get("hostname", b"")), "dhcp")

    def take(self) -> dict[tuple[str, str, str, str], Observation]:
        """What was seen since the last call."""
        result, self.seen = self.seen, {}
        return result
