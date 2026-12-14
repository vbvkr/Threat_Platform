"""Stored flows as data frames, and the fields that rules may use."""

from collections.abc import Iterator

import numpy as np
import pandas as pd
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.detection.conditions import FieldSpec
from app.data import cic
from app.ml.features import CAPTURE_FEATURES
from app.models import NetworkFlow as F
from app.network.packets import TCP_FLAGS

FEATURE, FLAG = "feature:", "tcp_flag:"
FLOW_FIELDS: dict[str, FieldSpec] = {
    "protocol": FieldSpec("text", "TCP, UDP, ICMP and so on"),
    "src_ip": FieldSpec("ip", "Address that sent the first packet"),
    "dst_ip": FieldSpec("ip", "Address that received the first packet"),
    "src_port": FieldSpec("number", "Missing for protocols without ports"),
    "dst_port": FieldSpec("number", "Missing for protocols without ports"),
    "duration_seconds": FieldSpec("number", "First to last packet"),
    "fwd_packets": FieldSpec("number", "Packets from the source"),
    "bwd_packets": FieldSpec("number", "Packets from the destination"),
    "total_packets": FieldSpec("number", "Packets in both directions"),
    "fwd_bytes": FieldSpec("number", "Transport payload from the source"),
    "bwd_bytes": FieldSpec("number", "Transport payload from the destination"),
    "total_bytes": FieldSpec("number", "Transport payload in both directions"),
    "wire_bytes": FieldSpec("number", "Bytes on the wire, including headers"),
    "termination": FieldSpec("text", "fin, active_timeout, idle_timeout, end_of_capture, monitoring_stopped or evicted"),
    "complete": FieldSpec("bool", "False when the flow was cut short"),
    **{f"{FLAG}{n}": FieldSpec("number", f"TCP packets with the {n} flag; missing for other protocols") for n in TCP_FLAGS},
    **{f"{FEATURE}{n}": FieldSpec("number", f"Validated model feature ({cic.feature_unit(n) or 'no unit'}); missing when undefined")
       for n in CAPTURE_FEATURES},
}
_DERIVED = {
    "duration_seconds": F.duration_us / 1e6, "total_packets": F.fwd_packets + F.bwd_packets, "total_bytes": F.fwd_bytes + F.bwd_bytes,
}
KEYS = ("src_ip", "dst_ip", "src_port", "dst_port", "protocol")
CHUNK = 20_000


def sql_column(name: str):
    if name.startswith(FEATURE):
        return F.features[name.removeprefix(FEATURE)].as_float()
    return _DERIVED[name] if name in _DERIVED else getattr(F, name)


def load(session: Session, stmt: Select, fields: list[str]) -> Iterator[pd.DataFrame]:
    """Frames of at most CHUNK rows with id, times and only the requested fields, ordered by flow id."""
    flags = [f for f in fields if f.startswith(FLAG)]
    plain = list(dict.fromkeys([*KEYS, *(f for f in fields if f not in flags)]))
    columns = [F.id.label("id"), F.started_at.label("started_at"), F.ended_at.label("ended_at"),
               F.capture_id.label("capture_id"), F.session_id.label("session_id"),
               *(sql_column(f).label(f) for f in plain)]
    if flags:
        columns.append(F.observations["tcp_flags"].label("_flags"))
    last = 0
    base = stmt.with_only_columns(*columns, maintain_column_froms=True).order_by(None).order_by(F.id).limit(CHUNK)
    while True:
        rows = session.execute(base.where(F.id > last)).all()
        if not rows:
            return
        frame = pd.DataFrame(rows, columns=[c.name for c in columns])
        last = int(frame["id"].iloc[-1])
        for name in ("started_at", "ended_at"):
            frame[name] = pd.to_datetime(frame[name], utc=True)
        if flags:
            counts = frame.pop("_flags")
            for name in flags:
                key = name.removeprefix(FLAG)
                # A stored flag table without this flag means zero; no table means the protocol has no flags.
                frame[name] = [float(c.get(key, 0)) if c is not None else np.nan for c in counts]
        for name in frame.columns:
            if name in FLOW_FIELDS and FLOW_FIELDS[name].kind == "number":
                frame[name] = pd.to_numeric(frame[name], errors="coerce").astype(float)
        yield frame
        if len(rows) < CHUNK:
            return


def context_flows(capture_id=None, session_id=None) -> Select:
    """Flows of one context. A capture without a session means its original analysis, never its replays."""
    if session_id is not None:
        return select(F).where(F.session_id == session_id)
    return select(F).where(F.capture_id == capture_id, F.session_id.is_(None))
