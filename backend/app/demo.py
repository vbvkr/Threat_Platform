"""Build the demonstration files, or load them into the running platform. Run inside backend.

  python -m app.demo          writes the files to the folder demo
  python -m app.demo load     uploads the labelled CSV and the capture through the API on port 8000 and scores the CSV.
                              Names start with "DEMO". Nothing is uploaded twice. Both can be deleted on their pages.

  cic-demo-labelled.csv       about 2,300 original rows of CIC-IDS-Collection from the validation part of the split
  cic-demo-labelled.parquet   the same rows as Parquet
  cic-demo-unlabelled.csv     the same rows without labels
  incompatible-schema.csv     the same rows with half of the features, to show a refused schema
  generated-office-traffic.pcap  GENERATED packets. No real network was recorded

Training rows are never used, so the results on these files are not results on known rows. The validation rows did
guide the choice of settings. The flows of the capture take packet counts, sizes and times from randomly chosen
validation rows. Addresses, ports and names are invented for the story, and flows are not selected by what a model
says about them. The capture shows the workflow. It does not measure detection quality.
"""

import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from app.core.config import PROJECT_ROOT, get_settings
from app.database.session import session_scope
from app.ml import data
from app.network.compatibility import primary_split

FOLDER = PROJECT_ROOT / "demo"
SEED = 20261214
CAPTURE_NAME = "DEMO generated office traffic"
ROWS_NAME = "DEMO labelled CIC rows"
START = 1_796_979_600  # 2026-12-11 09:00:00 UTC
GATEWAY_MAC = "02:10:20:00:00:01"
LAN = {  # address: (MAC, name)
    "10.20.0.10": ("02:10:20:00:00:10", "dc01.lab.example"), "10.20.0.20": ("02:10:20:00:00:20", "web01.lab.example"),
    "10.20.0.30": ("02:10:20:00:00:30", "files01.lab.example"), "10.20.0.41": ("02:10:20:00:00:41", "ws-anna.lab.example"),
    "10.20.0.42": ("02:10:20:00:00:42", "ws-ben.lab.example"), "10.20.0.43": ("02:10:20:00:00:43", "ws-chloe.lab.example"),
    "10.20.0.66": ("02:10:20:00:00:66", None),
}


def labelled_rows() -> pd.DataFrame:
    with session_scope() as session:
        info = data.load_split_info(session, primary_split(session))
    _, labels, source = data.load_rows(info, "validation", info.preprocessor.features[:1])
    rng, chosen = np.random.default_rng(SEED), []
    for name in np.unique(labels):
        positions = np.flatnonzero(labels == name)
        chosen.append(rng.choice(positions, min(len(positions), 800 if name == info.benign else 50), replace=False))
    wanted = np.sort(source[np.concatenate(chosen)])
    parts, start = [], 0
    reader = pq.ParquetFile(get_settings().datasets_root / "cic-collection.parquet")
    for batch in reader.iter_batches(batch_size=200_000):
        inside = wanted[(wanted >= start) & (wanted < start + len(batch))] - start
        if len(inside):
            parts.append(batch.take(inside).to_pandas())
        start += len(batch)
    return pd.concat(parts, ignore_index=True)


# ---------------------------------------------------------------- generated capture

def _sizes(count: int, total: float, largest: float) -> list[int]:
    """Payload sizes with the given number, sum and maximum: large ones first in the middle, empty ones at the ends."""
    count, total, largest = int(count), int(total), int(largest)
    sizes, left = [], total
    while len(sizes) < count:
        size = min(largest, left)
        rest = count - len(sizes) - 1
        if left - size > rest * largest:
            size = left - rest * largest
        sizes.append(max(0, size))
        left -= size
    return sizes


def _flow(row: pd.Series, at: float, client: str, server: str, sport: int, dport: int, tcp: bool = True) -> list[tuple]:
    """(time, from client, payload, flags) of one flow with the counts, sizes and duration of a dataset row."""
    nf, nb = int(row["Total Fwd Packets"]), int(row["Total Backward Packets"])
    fwd = _sizes(nf, row["Fwd Packets Length Total"], row["Fwd Packet Length Max"])
    bwd = _sizes(nb, row["Bwd Packets Length Total"], row["Bwd Packet Length Max"])
    if tcp:  # Handshake packets carry no data, so data moves behind them where the counts allow it.
        fwd.sort(key=lambda s: s == 0)
        fwd = [s for s in fwd if not s][:1] + [s for s in fwd if s] + [s for s in fwd if not s][1:]
        bwd = [s for s in bwd if not s][:1] + [s for s in bwd if s] + [s for s in bwd if not s][1:]
    order = [True]
    f, b = nf - 1, nb
    while f or b:
        forward = f > 0 and (b == 0 or f / max(nf, 1) > b / max(nb, 1))
        order.append(forward)
        f, b = f - forward, b - (not forward)
    n = len(order)
    largest, duration = float(row["Flow IAT Max"]), float(row["Flow Duration"])
    gaps = np.full(max(n - 1, 0), max(duration - largest, 0) / max(n - 2, 1))
    if n > 1:
        gaps[min(n - 2, n // 2)] = largest if n > 2 else duration
    times = at + np.concatenate([[0], np.cumsum(gaps)]) / 1e6
    result, seen = [], {True: 0, False: 0}
    for i, forward in enumerate(order):
        size = (fwd if forward else bwd)[seen[forward]]
        flags = None
        if tcp:
            flags = "S" if i == 0 else "SA" if not forward and not seen[False] and not size else "FA" if i == n - 1 else "PA" if size else "A"
        seen[forward] += 1
        result.append((float(times[i]), client if forward else server, server if forward else client,
                       sport if forward else dport, dport if forward else sport, size, flags))
    return result


def capture(rows: pd.DataFrame, path: Path) -> int:
    from scapy.layers.dns import DNS, DNSQR, DNSRR
    from scapy.layers.inet import IP, TCP, UDP
    from scapy.layers.l2 import ARP, Ether
    from scapy.packet import Padding, Raw
    from scapy.utils import wrpcap

    rng = np.random.default_rng(SEED)
    mac = lambda ip: LAN.get(ip, (GATEWAY_MAC, None))[0]  # noqa: E731
    frames, ports = [], iter(range(49_200, 65_000))

    def add(time, src, dst, layer, payload=b""):
        frame = Ether(bytes(Ether(src=mac(src), dst=mac(dst)) / IP(src=src, dst=dst) / layer / Raw(payload)))
        if len(frame) < 60:
            frame = frame / Padding(b"\x00" * (60 - len(frame)))
        frame.time = time
        frames.append(frame)

    def story(label: str, count: int, first: float, last: float, clients: list[str], servers: list[tuple[str, int]], where=None):
        pool = rows[(rows["Label"] == label) & (rows["Total Fwd Packets"] + rows["Total Backward Packets"] <= 60) & (rows["Flow Duration"] < 60e6)]
        pool = pool[pool[["Fwd Packet Length Max", "Bwd Packet Length Max"]].max(axis=1) <= 9_000]
        pool = pool if where is None else pool[where(pool)]
        chosen = pool.iloc[rng.integers(0, len(pool), count)]
        for (_, row), at in zip(chosen.iterrows(), np.sort(rng.uniform(first, last, count))):
            client, (server, port) = clients[rng.integers(len(clients))], servers[rng.integers(len(servers))]
            for time, src, dst, sport, dport, size, flags in _flow(row, START + at, client, server, next(ports), port):
                add(time, src, dst, TCP(sport=sport, dport=dport, flags=flags, window=8192), b"\x00" * size)

    # Names and hardware addresses, as a local network shows them.
    people = ["10.20.0.41", "10.20.0.42", "10.20.0.43"]
    for i, (ip, (hardware, name)) in enumerate(LAN.items()):
        arp = Ether(src=hardware, dst=mac("10.20.0.10")) / ARP(op=2, hwsrc=hardware, psrc=ip, hwdst=mac("10.20.0.10"), pdst="10.20.0.10")
        arp.time = START + i * 0.2
        frames.append(arp)
        if name:
            asker, port = people[i % 3], next(ports)
            question = DNSQR(qname=name)
            add(START + 2 + i, asker, "10.20.0.10", UDP(sport=port, dport=53), bytes(DNS(id=i, rd=1, qd=question)))
            add(START + 2.01 + i, "10.20.0.10", asker, UDP(sport=53, dport=port),
                bytes(DNS(id=i, qr=1, aa=1, qd=question, an=DNSRR(rrname=name, rdata=ip, ttl=300))))

    web = [("203.0.113.20", 443), ("203.0.113.21", 443), ("198.51.100.14", 443), ("198.51.100.30", 80), ("10.20.0.30", 445), ("10.20.0.20", 80)]
    two_way = lambda p: (p["Total Backward Packets"] > 1) & (p["Total Fwd Packets"] > 2)  # noqa: E731
    story("Benign", 420, 10, 1780, people, web, two_way)
    # 1. An unnamed host scans the domain controller: 160 ports in 40 seconds, all refused.
    for i, port in enumerate(rng.permutation(np.arange(1, 1025))[:160]):
        source, at = next(ports), START + 300 + i / 4
        add(at, "10.20.0.66", "10.20.0.10", TCP(sport=source, dport=int(port), flags="S", window=1024))
        add(at + 0.0004, "10.20.0.10", "10.20.0.66", TCP(sport=int(port), dport=source, flags="RA", window=0))
    # 2. It then tries SSH logins on the file server.
    story("Bruteforce-SSH", 60, 420, 600, ["10.20.0.66"], [("10.20.0.30", 22)])
    # 3. An outside host floods the web server.
    story("DoS-Hulk", 260, 900, 990, ["203.0.113.99"], [("10.20.0.20", 80)])
    # 4. A workstation contacts one outside address every 30 seconds.
    beacon = rows[rows["Label"] == "Botnet"]
    beacon = beacon[(beacon["Total Backward Packets"] > 0) & (beacon["Flow Duration"] < 5e6)]
    for i in range(50):
        row = beacon.iloc[rng.integers(len(beacon))]
        for time, src, dst, sport, dport, size, flags in _flow(row, START + 200 + 30 * i, "10.20.0.43", "198.51.100.77", next(ports), 8080):
            add(time, src, dst, TCP(sport=sport, dport=dport, flags=flags, window=8192), b"\x00" * size)
    frames.sort(key=lambda f: f.time)
    wrpcap(str(path), frames)
    return len(frames)


def build() -> None:
    FOLDER.mkdir(exist_ok=True)
    rows = labelled_rows()
    rows.to_csv(FOLDER / "cic-demo-labelled.csv", index=False)
    rows.to_parquet(FOLDER / "cic-demo-labelled.parquet", index=False)
    unlabelled = rows.drop(columns=["Label", "ClassLabel"])
    unlabelled.to_csv(FOLDER / "cic-demo-unlabelled.csv", index=False)
    unlabelled.iloc[:400, ::2].to_csv(FOLDER / "incompatible-schema.csv", index=False)
    packets = capture(rows, FOLDER / "generated-office-traffic.pcap")
    print(f"{len(rows)} rows and {packets} generated packets written to {FOLDER}")


def load(api: str) -> None:
    import httpx

    with httpx.Client(base_url=f"{api}/api/v1", timeout=120) as client:
        def call(method: str, path: str, **options):
            response = client.request(method, path, **options)
            if response.is_error:
                raise SystemExit(f"{method} {path}: {response.text}")
            return response.json()

        def wait(path: str, done: tuple[str, ...], part=lambda d: d):
            for _ in range(300):
                record = part(call("GET", path))
                if record["status"] in done:
                    return record
                if record["status"] in ("failed", "cancelled"):
                    raise SystemExit(f"{path} ended as {record['status']}: {record.get('error_message')}")
                time.sleep(1)
            raise SystemExit(f"{path} did not finish within five minutes.")

        def send(path: str, file: str, **fields):
            with (FOLDER / file).open("rb") as handle:
                return call("POST", path, files={"file": (file, handle)}, data=fields)

        if any(c["name"] == CAPTURE_NAME for c in call("GET", "/captures", params={"page_size": 200})["items"]):
            print(f"Already there: {CAPTURE_NAME}")
        else:
            found = send("/captures", "generated-office-traffic.pcap", name=CAPTURE_NAME)["capture"]
            found = wait(f"/captures/{found['id']}", ("ready",))
            print(f"Loaded: {CAPTURE_NAME} ({found['flow_count']} flows)")
        if any(d["name"] == ROWS_NAME for d in call("GET", "/datasets", params={"page_size": 200})["items"]):
            print(f"Already there: {ROWS_NAME}")
            return
        dataset = send("/datasets/uploads", "cic-demo-labelled.csv", name=ROWS_NAME, description="Original CIC-IDS-Collection rows from the validation part")["dataset"]
        wait(f"/datasets/{dataset['id']}", ("ready",), lambda d: d["current"])
        run = call("POST", "/inference/datasets", json={"dataset_id": dataset["id"], "anomaly": True, "label_column": "ClassLabel"})
        run = wait(f"/inference/runs/{run['id']}", ("completed",))
        print(f"Loaded and scored: {ROWS_NAME} ({run['row_count']} rows)")


if __name__ == "__main__":
    if sys.argv[1:2] == ["load"]:
        if not FOLDER.exists():
            build()
        load(sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8000")
    else:
        build()
