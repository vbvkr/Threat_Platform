"""Feature sets and the evidence that decides which features a packet capture can reproduce.

CIC-IDS-Collection was exported by CICFlowMeter. Its packet captures are not available
locally, so a capture cannot be compared with a dataset row directly. Instead every
definition is tested as an arithmetic identity inside the dataset itself (`measure_evidence`),
which also exposes the extractor's quirks. Only features whose definition is confirmed this
way enter the "capture" feature set.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.data import cic

# CICFlowMeter constants, confirmed by the data: Flow Duration never exceeds 120 s and the
# smallest non-zero Idle Min is 5,000,001 microseconds.
ACTIVE_TIMEOUT_US = cic.FLOW_TIMEOUT_US
IDLE_THRESHOLD_US = 5_000_000
ETHERNET_PADDING = 6  # A 54-byte TCP/IPv4 frame is padded to the 60-byte Ethernet minimum.

CONFIRMED, PROBABLE, UNRELIABLE = "confirmed", "probable", "unreliable"
BIDIRECTIONAL = "both directions"
FORWARD = "forward: packets from the sender of the flow's first packet"
BACKWARD = "backward: packets towards the sender of the flow's first packet"


@dataclass(frozen=True)
class Definition:
    name: str
    status: str
    definition: str
    note: str = ""

    @property
    def direction(self) -> str:
        if self.name.startswith(("Fwd", "Total Fwd", "Init Fwd", "Subflow Fwd", "Avg Fwd")):
            return FORWARD
        if self.name.startswith(("Bwd", "Total Backward", "Init Bwd", "Subflow Bwd", "Avg Bwd")):
            return BACKWARD
        return BIDIRECTIONAL


def _length(side: str) -> list[Definition]:
    return [
        Definition(f"{side} Packet Length Max", CONFIRMED, "largest transport payload"),
        Definition(f"{side} Packet Length Mean", CONFIRMED, "total payload / packets"),
        Definition(f"{side} Packet Length Std", CONFIRMED, "sample standard deviation (n-1) of payload sizes"),
    ]


def _iat(side: str, total: bool) -> list[Definition]:
    head = [Definition(f"{side} IAT Total", CONFIRMED, "last minus first packet time in this direction")] if total else []
    return head + [
        Definition(f"{side} IAT Mean", CONFIRMED, "mean gap between consecutive packets; 0 without gaps"),
        Definition(f"{side} IAT Std", CONFIRMED, "sample standard deviation (n-1) of gaps"),
        Definition(f"{side} IAT Max", CONFIRMED, "largest gap"),
        Definition(f"{side} IAT Min", CONFIRMED, "smallest gap"),
    ]


_HEADER = (
    "Corrupt in part of the dataset: zero or far above any legal header size, concentrated in DDoS and DoS "
    "rows. A model would learn the corruption."
)
_FLAG = (
    "The dataset stores only 0 or 1, and SYN is set in about 4% of TCP flows although nearly every TCP flow "
    "starts with one. The real counting rule is unknown."
)
_IDLE = (
    "The 5 s threshold is confirmed, but gaps that end in a FIN are not recorded and the active period rule "
    "cannot be tested from the rows."
)
_WINDOW = "TCP only (-1 otherwise). Reflects operating systems of the original testbed, and "

DEFINITIONS: list[Definition] = [
    Definition("Flow Duration", CONFIRMED, "last minus first packet time"),
    Definition("Total Fwd Packets", CONFIRMED, "packet count"),
    Definition("Total Backward Packets", CONFIRMED, "packet count"),
    Definition("Fwd Packets Length Total", CONFIRMED, "sum of transport payload"),
    Definition("Bwd Packets Length Total", CONFIRMED, "sum of transport payload"),
    *_length("Fwd"),
    *_length("Bwd"),
    Definition("Flow Bytes/s", CONFIRMED, "payload of both directions / duration"),
    Definition("Flow Packets/s", CONFIRMED, "packets of both directions / duration"),
    *_iat("Flow", total=False),
    *_iat("Fwd", total=True),
    *_iat("Bwd", total=True),
    Definition("Fwd PSH Flags", UNRELIABLE, "unknown", _FLAG),
    Definition("Fwd Header Length", UNRELIABLE, "sum of TCP or UDP header sizes", _HEADER),
    Definition("Bwd Header Length", UNRELIABLE, "sum of TCP or UDP header sizes", _HEADER),
    Definition("Fwd Packets/s", CONFIRMED, "packets / flow duration"),
    Definition("Bwd Packets/s", CONFIRMED, "packets / flow duration"),
    Definition("Packet Length Max", CONFIRMED, "largest payload"),
    Definition("Packet Length Mean", CONFIRMED, "mean payload where the first packet counts twice",
               "CICFlowMeter quirk, reproduced on purpose"),
    Definition("Packet Length Std", CONFIRMED, "sample standard deviation where the first packet counts twice",
               "CICFlowMeter quirk, reproduced on purpose"),
    Definition("Packet Length Variance", CONFIRMED, "square of Packet Length Std"),
    Definition("SYN Flag Count", UNRELIABLE, "unknown", _FLAG),
    Definition("URG Flag Count", UNRELIABLE, "unknown", _FLAG),
    Definition("Avg Packet Size", CONFIRMED, "(total payload + first payload) / packets",
               "CICFlowMeter quirk, reproduced on purpose"),
    Definition("Subflow Bwd Bytes", CONFIRMED, "equals Bwd Packets Length Total"),
    Definition("Init Fwd Win Bytes", PROBABLE, "unscaled TCP window of the first forward packet",
               _WINDOW + "cannot be confirmed from the rows."),
    Definition("Init Bwd Win Bytes", PROBABLE, "unscaled TCP window of a backward packet",
               _WINDOW + "CICFlowMeter versions differ on which packet is used."),
    Definition("Fwd Act Data Packets", CONFIRMED, "packets with payload, not counting the flow's first packet"),
    Definition("Fwd Seg Size Min", UNRELIABLE, "smallest TCP or UDP header", _HEADER),
    *[Definition(f"{k} {s}", PROBABLE, f"{k.lower()} periods separated by gaps over 5 s", _IDLE)
      for k in ("Active", "Idle") for s in ("Mean", "Std", "Max", "Min")],
]
BY_NAME = {d.name: d for d in DEFINITIONS}
CAPTURE_FEATURES = [d.name for d in DEFINITIONS if d.status == CONFIRMED]
LENGTH_FEATURES = [
    n for n in CAPTURE_FEATURES
    if "Length" in n or n in ("Flow Bytes/s", "Avg Packet Size", "Subflow Bwd Bytes", "Fwd Act Data Packets")
]


def select_features(available: list[str], feature_set: str) -> list[str]:
    """Columns of a feature set, in the order of the split's own feature schema."""
    return list(available) if feature_set == "full" else [n for n in available if n in set(CAPTURE_FEATURES)]


def harmonise_padding(frame: pd.DataFrame) -> pd.DataFrame:
    """Treat flows whose largest payload is exactly 6 bytes as flows without payload.

    Some CICFlowMeter versions counted Ethernet padding as payload. The extractor here follows
    the IP length and never does, so without this step a model would learn a value that live
    traffic cannot show (half of all port scans carry it).
    """
    if "Packet Length Max" not in frame:
        return frame
    padded = (frame["Packet Length Max"] == ETHERNET_PADDING).to_numpy()
    if not padded.any():
        return frame
    frame = frame.copy()
    frame.loc[padded, [n for n in LENGTH_FEATURES if n in frame]] = 0.0
    return frame


# Many source rows hold IAT values rounded to three significant digits.
THREE = "for three packets, within 1% of the largest term"


def measure_evidence(frame: pd.DataFrame) -> dict[str, list[dict]]:
    """Test each definition on dataset rows. Returns agreement per feature."""
    d = frame
    f, b = d["Total Fwd Packets"], d["Total Backward Packets"]
    n = f + b
    fwd, bwd = d["Fwd Packets Length Total"], d["Bwd Packets Length Total"]
    total, duration = fwd + bwd, d["Flow Duration"]
    moving, root2 = duration > 0, np.sqrt(2)
    everything = pd.Series(True, d.index)
    first_twice = d["Packet Length Mean"] * (n + 1)
    # name -> (identity, expected, rows where it applies, tolerance). The tolerance is relative to the
    # expected value or, where two rounded values are subtracted, 1% of the given larger quantity.
    tests = {
        "Flow Duration": ("Duration = 2 x Flow IAT Mean for three packets", 2 * d["Flow IAT Mean"], n == 3, 0.02),
        "Fwd Packet Length Mean": ("Total / packets", fwd / f, f > 0, 1e-3),
        "Bwd Packet Length Mean": ("Total / packets", bwd / b, b > 0, 1e-3),
        "Fwd Packet Length Std": ("|2 Max - Total| / sqrt 2 for two packets",
                                  (2 * d["Fwd Packet Length Max"] - fwd).abs() / root2, f == 2, 2e-3),
        "Bwd Packet Length Std": ("|2 Max - Total| / sqrt 2 for two packets",
                                  (2 * d["Bwd Packet Length Max"] - bwd).abs() / root2, b == 2, 2e-3),
        "Flow Bytes/s": ("payload / duration", total / duration * 1e6, moving, 2e-3),
        "Flow Packets/s": ("packets / duration", n / duration * 1e6, moving, 2e-3),
        "Fwd Packets/s": ("forward packets / duration", f / duration * 1e6, moving, 2e-3),
        "Bwd Packets/s": ("backward packets / duration", b / duration * 1e6, moving, 2e-3),
        "Flow IAT Mean": ("duration / (packets - 1)", duration / (n - 1), n > 1, 0.02),
        "Flow IAT Max": (f"Max + Min = duration {THREE}", duration - d["Flow IAT Min"], n == 3, duration),
        "Flow IAT Min": (f"Max + Min = duration {THREE}", duration - d["Flow IAT Max"], n == 3, duration),
        "Flow IAT Std": (f"(Max - Min) / sqrt 2 {THREE}",
                         (d["Flow IAT Max"] - d["Flow IAT Min"]) / root2, n == 3, duration),
        "Packet Length Max": ("max of both directions",
                              np.maximum(d["Fwd Packet Length Max"], d["Bwd Packet Length Max"]), everything, 1e-3),
        "Packet Length Std": ("sample deviation of [fwd, fwd, bwd] for one packet each way",
                              (fwd - bwd).abs() / np.sqrt(3), (f == 1) & (b == 1), 2e-3),
        "Packet Length Variance": ("Std squared", d["Packet Length Std"] ** 2, everything, 5e-3),
        "Avg Packet Size": ("Packet Length Mean x (n + 1) / n", first_twice / n, everything, 1e-3),
        "Subflow Bwd Bytes": ("equals Bwd Packets Length Total", bwd, everything, 1e-3),
        "Fwd Act Data Packets": ("packets - 1 when every forward packet has the same payload", f - 1,
                                 (d["Fwd Packet Length Std"] == 0) & (fwd > 0) & (b == 0), 0),
        "Fwd Seg Size Min": ("8, or 20 to 60, bytes",
                             d["Fwd Seg Size Min"].where(d["Fwd Seg Size Min"].isin([8]) | d["Fwd Seg Size Min"].between(20, 60), -9),
                             everything, 0),
        "Idle Max": ("equals Flow IAT Max when that exceeds 5 s", d["Flow IAT Max"],
                     d["Flow IAT Max"] > IDLE_THRESHOLD_US, 0.02),
        "SYN Flag Count": ("1 for TCP flows", everything.astype(float), d["Fwd Seg Size Min"] >= 20, 0),
    }
    for side, count in (("Fwd", f), ("Bwd", b)):
        total_iat, high, low = d[f"{side} IAT Total"], d[f"{side} IAT Max"], d[f"{side} IAT Min"]
        tests[f"{side} IAT Total"] = (f"Max + Min {THREE}", high + low, count == 3, total_iat)
        tests[f"{side} IAT Mean"] = ("Total / (packets - 1)", total_iat / (count - 1), count > 1, 0.02)
        tests[f"{side} IAT Max"] = (f"Total - Min {THREE}", total_iat - low, count == 3, total_iat)
        tests[f"{side} IAT Min"] = (f"Total - Max {THREE}", total_iat - high, count == 3, total_iat)
        tests[f"{side} IAT Std"] = (f"(Max - Min) / sqrt 2 {THREE}", (high - low) / root2, count == 3, total_iat)
        header = d[f"{side} Header Length"]
        tests[f"{side} Header Length"] = ("between 8 and 60 bytes per packet",
                                          header.where(header.between(8 * count, 60 * count), -9), count > 0, 0)

    result: dict[str, dict] = {}
    for name, (identity, expected, where, tolerance) in tests.items():
        usable = where & d[name].notna() & np.isfinite(expected)
        allowed = 0.01 * tolerance if isinstance(tolerance, pd.Series) else tolerance * expected.abs()
        smallest = 1.0 if "IAT" in name or name in ("Flow Duration", "Idle Max") else 0.011  # rounding of stored digits
        close = (d[name] - expected).abs() <= np.maximum(smallest, allowed)
        per_class = close[usable].groupby(d[cic.BROAD_LABEL][usable]).mean()
        result[name] = {
            "identity": identity,
            "rows_tested": int(usable.sum()),
            "agreement": round(float(close[usable].mean()), 6),
            "lowest_class_agreement": round(float(per_class.min()), 6),
        }
    # (n + 1) denominators: the first payload they imply must be a possible one.
    implied = first_twice - total
    limit = d["Packet Length Max"]
    result["Packet Length Mean"] = {
        "identity": "Mean x (n + 1) - Total lies between 0 and the largest payload",
        "rows_tested": len(d),
        "agreement": round(float(((implied >= -1) & (implied <= limit + 1)).mean()), 6),
        "lowest_class_agreement": None,
    }
    return result
