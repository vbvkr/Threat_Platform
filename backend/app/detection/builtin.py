"""Built-in behaviour checks and traffic statistics.

These are simple heuristics with fixed, visible limits. They describe behaviour that deserves a look.
They are not attack signatures, and normal software (backups, monitoring, browsers) can trigger them.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from app.detection.rules import WindowRule, match_windows, parse


@dataclass(frozen=True)
class Behaviour:
    name: str
    version: int
    title: str
    description: str
    severity: str
    rule: WindowRule | None = None

    @property
    def key(self) -> str:
        return f"{self.name}@{self.version}"


BEHAVIOURS = [
    Behaviour("port-fan-out", 1, "One host contacted many ports of another", "At least 30 different destination ports between two hosts within 60 seconds.",
              "medium", parse({"kind": "window", "group_by": ["src_ip", "dst_ip"], "window_seconds": 60,
                               "conditions": [{"metric": "distinct", "field": "dst_port", "value": 30}]})),
    Behaviour("host-fan-out", 1, "One host contacted many hosts on one port", "At least 30 different destinations on one port within 60 seconds.",
              "medium", parse({"kind": "window", "group_by": ["src_ip", "dst_port"], "window_seconds": 60,
                               "conditions": [{"metric": "distinct", "field": "dst_ip", "value": 30}]})),
    Behaviour("unanswered-connections", 1, "Repeated connection attempts without a reply",
              "At least 30 TCP flows with a SYN and no packet from the destination, between two hosts within 60 seconds.", "low",
              parse({"kind": "window", "group_by": ["src_ip", "dst_ip"], "window_seconds": 60,
                     "filter": {"all": [{"field": "tcp_flag:SYN", "op": "gte", "value": 1}, {"field": "bwd_packets", "op": "eq", "value": 0}]},
                     "conditions": [{"metric": "count", "value": 30}]})),
]
REGULAR = Behaviour("regular-contact", 1, "Contact at very regular intervals",
                    "At least 10 flows to one destination port whose start intervals have a median of 5 seconds or more and vary by 10% or less. "
                    "Checked over the whole capture or session.", "low")
VOLUME = Behaviour("volume-peak", 1, "Traffic volume peak",
                   "A minute whose flows carry at least 5 times the median volume and lie more than 6 scaled median deviations above it. "
                   "Needs at least 10 minutes with traffic. A flow counts in the minute in which it starts.", "info")


def catalogue() -> list[dict[str, Any]]:
    return [
        {"name": b.name, "version": b.version, "source": "statistic" if b is VOLUME else "behaviour", "title": b.title,
         "description": b.description, "severity": b.severity, "definition": b.rule.model_dump(mode="json", by_alias=True) if b.rule else None}
        for b in (*BEHAVIOURS, REGULAR, VOLUME)
    ]


def window_matches(frame: pd.DataFrame):
    for behaviour in BEHAVIOURS:
        for match in match_windows(behaviour.rule, frame)[0]:
            yield behaviour, match


def regular_contacts(frame: pd.DataFrame) -> list[dict[str, Any]]:
    found = []
    for (src, dst, port), group in frame.dropna(subset=["dst_port"]).groupby(["src_ip", "dst_ip", "dst_port"]):
        if len(group) < 10:
            continue
        starts = np.sort(group["started_at"].astype("datetime64[us, UTC]").astype("int64").to_numpy()) / 1e6
        gaps = np.diff(starts)
        median, variation = float(np.median(gaps)), float(gaps.std() / gaps.mean()) if gaps.mean() > 0 else np.inf
        if median >= 5 and variation <= 0.10:
            found.append({
                "group": {"src_ip": src, "dst_ip": dst, "dst_port": int(port)}, "flows": len(group), "flow_ids": sorted(map(int, group["id"])),
                "measured": [{"metric": "variation of intervals", "value": round(variation, 4), "op": "lte", "threshold": 0.10},
                             {"metric": "median interval in seconds", "value": round(median, 3), "op": "gte", "threshold": 5}],
                "first": group["started_at"].min(), "last": group["ended_at"].max(),
            })
    return found


def volume_peaks(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    minute = frame["started_at"].dt.floor("min")
    volume = frame.groupby(minute)["wire_bytes"].sum()
    if len(volume) < 10:
        return []
    median = float(volume.median())
    limit = max(5 * median, median + 6 * 1.4826 * float((volume - median).abs().median()))
    found = []
    for start, value in volume[volume > limit].items():
        rows = frame[minute == start]
        found.append({
            "group": {}, "flows": len(rows), "flow_ids": sorted(map(int, rows.nlargest(50, "wire_bytes")["id"])),
            "window_start": int(start.timestamp()), "window_seconds": 60,
            "measured": [{"metric": "wire bytes per minute", "value": float(value), "op": "gt", "threshold": round(limit, 1)}],
            "median_bytes_per_minute": median, "first": rows["started_at"].min(), "last": rows["ended_at"].max(),
        })
    return found
