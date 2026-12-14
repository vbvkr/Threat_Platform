"""Rule definitions and their evaluation on flows.

Window semantics
  - A flow belongs to a window through its start time: [window start, window start + window_seconds).
  - Windows are aligned to 1970-01-01 UTC, so live processing, a retry and a replay build identical windows.
  - step_seconds defaults to window_seconds, which gives adjacent windows. A smaller step gives overlapping
    windows, which also catch activity that crosses a window border.
  - Each capture or live session is evaluated on its own. Flows of different contexts are never added up.
  - Flows whose grouping value is unavailable are left out and counted.
"""

import hashlib
import json
from typing import Annotated, Any, Literal, Union

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from app.core.errors import AppError
from app.detection.conditions import Condition, evaluate, validate
from app.detection.flowframe import FLOW_FIELDS

GROUP_KEYS = ("host", "src_ip", "dst_ip", "src_port", "dst_port", "protocol")
DISTINCT_FIELDS = ("src_ip", "dst_ip", "src_port", "dst_port", "protocol")
MAX_OVERLAP = 12


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FlowRule(_Part):
    kind: Literal["flow"] = "flow"
    match: Condition


class Aggregate(_Part):
    metric: Literal["count", "distinct", "sum"] = Field(description="Flows, different values of a field, or the sum of a field")
    field: str | None = Field(None, max_length=100)
    op: Literal["gte", "gt"] = "gte"
    value: float = Field(gt=0, le=1e15, allow_inf_nan=False)

    @model_validator(mode="after")
    def check_field(self):
        if self.metric == "count" and self.field is not None:
            raise ValueError("'count' counts flows and takes no field")
        if self.metric == "distinct" and self.field not in DISTINCT_FIELDS:
            raise ValueError(f"'distinct' needs one of {list(DISTINCT_FIELDS)}")
        if self.metric == "sum" and (self.field not in FLOW_FIELDS or FLOW_FIELDS[self.field].kind != "number" or self.field.endswith("_port")):
            raise ValueError("'sum' needs a numeric flow field")
        return self

    @property
    def label(self) -> str:
        return self.metric if self.field is None else f"{self.metric}({self.field})"


class WindowRule(_Part):
    kind: Literal["window"] = "window"
    filter: Condition | None = Field(None, description="Only flows that match are counted")
    group_by: list[Literal[GROUP_KEYS]] = Field(min_length=1, max_length=4, description="'host' counts a flow for both of its addresses")
    window_seconds: int = Field(ge=1, le=86_400)
    step_seconds: int | None = Field(None, ge=1, description="Must divide window_seconds; null gives adjacent windows")
    conditions: list[Aggregate] = Field(min_length=1, max_length=4, description="All must hold")

    @model_validator(mode="after")
    def check(self):
        if len(set(self.group_by)) != len(self.group_by):
            raise ValueError("group_by contains a key twice")
        if "host" in self.group_by and {"src_ip", "dst_ip"} & set(self.group_by):
            raise ValueError("'host' cannot be combined with src_ip or dst_ip")
        if self.window_seconds % self.step or self.window_seconds // self.step > MAX_OVERLAP:
            raise ValueError(f"step_seconds must divide window_seconds into at most {MAX_OVERLAP} steps")
        return self

    @property
    def step(self) -> int:
        return self.step_seconds or self.window_seconds


Definition = Annotated[Union[FlowRule, WindowRule], Field(discriminator="kind")]
_adapter = TypeAdapter(Definition)


def parse(raw: dict[str, Any]) -> FlowRule | WindowRule:
    """Parse and fully check a stored or submitted definition."""
    from pydantic import ValidationError

    try:
        rule = raw if isinstance(raw, (FlowRule, WindowRule)) else _adapter.validate_python(raw)
    except ValidationError as exc:
        details = [{"location": list(e["loc"]), "message": e["msg"]} for e in exc.errors()[:20]]
        raise AppError("invalid_rule", "The rule definition is not valid.", 422, details) from exc
    condition = rule.match if rule.kind == "flow" else rule.filter
    if condition is not None:
        validate(condition, FLOW_FIELDS)
    return rule


def canonical(rule: FlowRule | WindowRule) -> dict[str, Any]:
    return rule.model_dump(mode="json", by_alias=True)


def content_hash(severity: str, definition: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([severity, definition], sort_keys=True).encode()).hexdigest()


def fields_used(rule: FlowRule | WindowRule) -> list[str]:
    condition = rule.match if rule.kind == "flow" else rule.filter
    used = validate(condition, FLOW_FIELDS) if condition is not None else []
    if rule.kind == "window":
        used += [k for k in rule.group_by if k != "host"] + [c.field for c in rule.conditions if c.field]
        used += ["src_ip", "dst_ip"] if "host" in rule.group_by else []
    return list(dict.fromkeys(used))


def match_flows(rule: FlowRule, frame: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    return evaluate(rule.match, frame, FLOW_FIELDS)


def flow_evidence(rule: FlowRule, row: pd.Series) -> dict[str, Any]:
    """The values that the rule looked at."""
    return {name: _plain(row[name]) for name in fields_used(rule)}


def _plain(value: Any) -> Any:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, float, np.number)):
        return int(value) if float(value).is_integer() else float(value)
    return str(value)


def match_windows(rule: WindowRule, frame: pd.DataFrame, keep_all: bool = False) -> tuple[list[dict[str, Any]], int]:
    """Return (matching windows ordered by time, flows that could not be decided).

    keep_all returns every window with its measured values, for comparing thresholds.
    """
    if frame.empty:
        return [], 0
    undetermined = np.zeros(len(frame), bool)
    if rule.filter is not None:
        true, undetermined = evaluate(rule.filter, frame, FLOW_FIELDS)
        frame = frame[true]
    if "host" in rule.group_by:
        frame = pd.concat([frame.assign(host=frame["src_ip"]), frame[frame["src_ip"] != frame["dst_ip"]].assign(host=lambda f: f["dst_ip"])])
    complete = frame[list(rule.group_by)].notna().all(axis=1)
    unknown, frame = int(undetermined.sum()) + int((~complete).sum()), frame[complete]
    if frame.empty:
        return [], unknown

    step, overlap = rule.step, rule.window_seconds // rule.step
    second = (frame["started_at"].astype("datetime64[us, UTC]").astype("int64") // 1_000_000).to_numpy()
    # A replay has both identifiers; its session is the context.
    frame = frame.assign(_context=frame["session_id"].where(frame["session_id"].notna(), frame["capture_id"]).astype(str))
    parts = [frame.assign(_window=(second // step - i) * step) for i in range(overlap)]
    grouped = pd.concat(parts, ignore_index=True).groupby(["_context", *rule.group_by, "_window"], sort=False)
    result = pd.DataFrame({"_flows": grouped.size()})
    passed = np.ones(len(result), bool)
    for number, condition in enumerate(rule.conditions):
        if condition.metric == "count":
            values = result["_flows"]
        else:
            values = grouped[condition.field].nunique() if condition.metric == "distinct" else grouped[condition.field].sum()
        result[f"_v{number}"] = values
        passed &= (values >= condition.value if condition.op == "gte" else values > condition.value).to_numpy()
    result["_first"], result["_last"] = grouped["started_at"].min(), grouped["ended_at"].max()
    if not keep_all:
        result = result[passed]
    matches = []
    for key, row in result.iterrows():
        group = dict(zip(rule.group_by, map(_plain, key[1:-1])))
        matches.append({
            "group": group, "window_start": int(key[-1]), "window_seconds": rule.window_seconds, "flows": int(row["_flows"]),
            "measured": [{"metric": c.label, "value": _plain(row[f"_v{i}"]), "op": c.op, "threshold": c.value}
                         for i, c in enumerate(rule.conditions)],
            "first": row["_first"], "last": row["_last"],
            "flow_ids": [] if keep_all else sorted(int(v) for v in grouped.get_group(key)["id"]),
            "context": key[0],
        })
    return sorted(matches, key=lambda m: (m["window_start"], json.dumps(m["group"], sort_keys=True))), unknown


LIMITS = {"max_overlap": MAX_OVERLAP, "group_by": list(GROUP_KEYS), "distinct_fields": list(DISTINCT_FIELDS)}
