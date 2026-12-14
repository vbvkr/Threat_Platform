"""Generated test data. TEST FIXTURE: synthetic values, never real traffic and never training data.

`flow_rows` imitates the structure of CIC-IDS-Collection, including its definitions, so the full
training and inference path can run in a disposable database within seconds.
"""

import numpy as np
import pandas as pd

from app.data import cic
from app.ml.features import DEFINITIONS

LABELS = {"Benign": ("Benign", 900), "DDoS-Syn": ("DDoS", 300), "DoS-Hulk": ("DoS", 300), "Portscan": ("Portscan", 150)}


def flow_rows(seed: int = 0, scale: float = 1.0) -> pd.DataFrame:
    """Rows in contiguous label blocks with separable but overlapping classes."""
    rng, parts = np.random.default_rng(seed), []
    names = [d.name for d in DEFINITIONS]
    for position, (label, (broad, count)) in enumerate(LABELS.items()):
        n = int(count * scale)
        frame = pd.DataFrame(
            {name: np.round(rng.lognormal(3 + (position + i % 3) * 0.6, 0.8, n), 3) for i, name in enumerate(names)}
        )
        frame["Flow Duration"] = rng.integers(1_000, 5_000_000, n)
        for name in names:
            low, high = cic.valid_range(name)
            frame[name] = frame[name].clip(low, high)
        frame[cic.DETAILED_LABEL], frame[cic.BROAD_LABEL] = label, broad
        parts.append(frame)
    return pd.concat(parts, ignore_index=True)


def write_capture(path, packets, pcapng: bool = False) -> None:
    from scapy.utils import wrpcap, wrpcapng

    (wrpcapng if pcapng else wrpcap)(str(path), packets)


def packet(time, src, dst, sport=None, dport=None, size=0, flags=None, window=1000, proto="TCP"):
    """One Ethernet frame at `time` seconds, with the 60-byte minimum that real frames have."""
    from scapy.layers.inet import ICMP, IP, TCP, UDP
    from scapy.layers.l2 import Ether
    from scapy.packet import Padding, Raw

    layer = {"TCP": lambda: TCP(sport=sport, dport=dport, flags=flags or "A", window=window),
             "UDP": lambda: UDP(sport=sport, dport=dport), "ICMP": ICMP}[proto]()
    frame = Ether(src="02:00:00:00:00:01", dst="02:00:00:00:00:02") / IP(src=src, dst=dst) / layer
    if size:
        frame = frame / Raw(b"x" * size)
    frame = Ether(bytes(frame))
    if len(frame) < 60:
        frame = frame / Padding(b"\x00" * (60 - len(frame)))
    frame.time = time
    return frame


CLIENT, SERVER, START = "192.0.2.10", "198.51.100.20", 1_700_000_000


def example_packets() -> list:
    """Four flows with known content: TCP closed by FIN, UDP exchange, one lone packet, ICMP."""
    tcp = [  # (offset in ms, from client, payload, flags)
        (0, True, 0, "S"), (10, False, 0, "SA"), (20, True, 0, "A"), (30, True, 100, "PA"),
        (50, False, 1400, "A"), (60, False, 600, "PA"), (100, True, 0, "A"), (400, True, 0, "FA"),
    ]
    frames = [
        packet(START + ms / 1000, *((CLIENT, SERVER, 40000, 80) if out else (SERVER, CLIENT, 80, 40000)), size, flags)
        for ms, out, size, flags in tcp
    ]
    frames += [
        packet(START + 1.0, CLIENT, SERVER, 5000, 53, 40, proto="UDP"),
        packet(START + 1.025, SERVER, CLIENT, 53, 5000, 120, proto="UDP"),
        packet(START + 2, CLIENT, SERVER, 5001, 53, 40, proto="UDP"),
        packet(START + 3, CLIENT, SERVER, proto="ICMP"), packet(START + 3.1, SERVER, CLIENT, proto="ICMP"),
    ]
    return frames
