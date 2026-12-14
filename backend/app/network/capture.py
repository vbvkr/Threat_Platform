"""Live capture on Windows through Npcap, and a truthful report of whether it is possible."""

import ctypes
import os
import queue
import sys
import time
from pathlib import Path

import psutil

from app.core.errors import AppError
from app.network.packets import RawPacket


def _npcap_folder() -> Path | None:
    root = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    for folder in (root / "Npcap", root):
        if (folder / "wpcap.dll").is_file():
            return folder
    return None


def _is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return hasattr(os, "geteuid") and os.geteuid() == 0


def _service_status() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        return psutil.win_service_get("npcap").status()
    except (psutil.Error, OSError):
        return None


def availability() -> dict:
    """Checks made now, without opening a capture."""
    folder, service = _npcap_folder(), _service_status()
    problems = []
    if folder is None:
        problems.append("Npcap is not installed (wpcap.dll was not found). Install it from https://npcap.com as administrator.")
    elif sys.platform == "win32" and service != "running":
        problems.append(f"The Npcap driver is not running (service status: {service or 'not found'}).")
    if not problems:
        from scapy.config import conf

        if not conf.use_pcap:
            problems.append("Scapy could not load Npcap. Restart the API after installing it.")
    return {
        "available": not problems, "problems": problems, "driver": "Npcap" if folder else None,
        "driver_service": service, "administrator": _is_admin(),
        "note": "Administrator rights are only needed when Npcap was installed with access restricted to administrators.",
    }


def interfaces() -> list[dict]:
    """Network interfaces as Windows reports them. Listing works without Npcap; capturing does not."""
    details = {}
    if sys.platform == "win32":
        from scapy.arch.windows import get_windows_if_list

        details = {i["name"]: i for i in get_windows_if_list()}
    stats, capturable = psutil.net_if_stats(), availability()["available"]
    result = []
    for name, addresses in psutil.net_if_addrs().items():
        state, extra = stats.get(name), details.get(name, {})
        result.append({
            "name": name, "description": extra.get("description"), "guid": extra.get("guid"),
            "addresses": [a.address for a in addresses if a.family.name in ("AF_INET", "AF_INET6")],
            "is_up": bool(state and state.isup), "speed_mbps": state.speed if state else None,
            "capture_available": capturable,
        })
    return sorted(result, key=lambda i: (not i["is_up"], i["name"]))


class LiveSource:
    """Puts packets of one interface into a bounded queue. When it is full, packets are counted as dropped."""

    def __init__(self, interface: str, limit: int):
        self.interface, self.queue, self.dropped = interface, queue.Queue(maxsize=limit), 0
        self._sniffer = None

    def start(self) -> None:
        state = availability()
        if not state["available"]:
            raise AppError("capture_unavailable", " ".join(state["problems"]), 503, state)
        from scapy.config import conf
        from scapy.sendrecv import AsyncSniffer

        try:
            # store=False and the bounded queue keep memory flat however long a session runs.
            self._sniffer = AsyncSniffer(iface=self.interface, prn=self._receive, store=False, promisc=False)
            self._layers = conf.l2types
            self._sniffer.start()
            time.sleep(0.5)
        except Exception as exc:  # Driver and permission problems arrive as many different types.
            raise AppError("capture_failed", f"The capture could not start: {str(exc)[:200]}", 503) from exc
        self.check()

    def check(self) -> None:
        if self._sniffer is not None and not self._sniffer.running:
            reason = getattr(self._sniffer, "exception", None) or "the interface closed"
            raise AppError("capture_failed", f"The capture stopped: {str(reason)[:200]}", 503)

    def _receive(self, packet) -> None:
        data = packet.original or bytes(packet)
        link = self._layers.layer2num.get(type(packet), 1)
        self.put(RawPacket(int(packet.time * 1_000_000), data, link, packet.wirelen or len(data)))

    def put(self, raw: RawPacket) -> None:
        try:
            self.queue.put_nowait(raw)
        except queue.Full:
            self.dropped += 1

    def stop(self) -> None:
        if self._sniffer is not None and self._sniffer.running:
            self._sniffer.stop()
