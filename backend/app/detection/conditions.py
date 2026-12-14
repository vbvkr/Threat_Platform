"""The structured condition language of rules, hunting queries and capture labels.

A condition is one of
    {"field": "dst_port", "op": "eq", "value": 22}
    {"all": [...]}, {"any": [...]}, {"not": {...}}
Fields and operators come from fixed lists. Nothing here is ever evaluated as code or SQL text.

Unavailable values follow three-valued logic: a comparison with a missing value is unknown, not false,
and the negation of unknown is unknown. Only a condition that is certainly true matches.
"""

import ipaddress
import math
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal, Union

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag
from sqlalchemy import and_, cast, not_, or_
from sqlalchemy.dialects.postgresql import INET

from app.core.errors import AppError

MAX_DEPTH, MAX_LEAVES, MAX_LIST = 5, 50, 500
COMPARE = ("eq", "ne", "gt", "gte", "lt", "lte")
OPERATORS = {
    "number": (*COMPARE, "between", "in", "not_in", "is_missing", "is_present"),
    "text": ("eq", "ne", "in", "not_in", "is_missing", "is_present"),
    "search": ("eq", "ne", "in", "not_in", "contains", "is_missing", "is_present"),
    "ip": ("eq", "ne", "in", "not_in", "in_subnet", "not_in_subnet", "is_missing", "is_present"),
    "time": ("gt", "gte", "lt", "lte", "between"),
    "bool": ("eq",),
    "id": ("eq", "in", "is_missing", "is_present"),
}
OPERATOR_HELP = {
    "eq": "equals", "ne": "differs", "gt": "greater than", "gte": "at least", "lt": "less than", "lte": "at most",
    "between": "a list of two limits, both included", "in": "one of a list", "not_in": "none of a list",
    "contains": "contains the text, ignoring case", "in_subnet": "inside a network such as 10.0.0.0/8",
    "not_in_subnet": "outside a network", "is_missing": "the value is not available", "is_present": "the value is available",
}


class _Node(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Leaf(_Node):
    field: str = Field(min_length=1, max_length=100)
    op: Literal["eq", "ne", "gt", "gte", "lt", "lte", "between", "in", "not_in", "contains", "in_subnet", "not_in_subnet",
                "is_missing", "is_present"]
    value: Any = None


class All(_Node):
    all_: list["Condition"] = Field(alias="all", min_length=1, max_length=MAX_LEAVES)


class AnyOf(_Node):
    any_: list["Condition"] = Field(alias="any", min_length=1, max_length=MAX_LEAVES)


class Not(_Node):
    not_: "Condition" = Field(alias="not")


def _kind(value: Any) -> str | None:
    if isinstance(value, BaseModel):
        return {Leaf: "leaf", All: "all", AnyOf: "any", Not: "not"}.get(type(value))
    if not isinstance(value, dict):
        return None
    return next((k for k in ("all", "any", "not") if k in value), "leaf")


Condition = Annotated[
    Union[Annotated[Leaf, Tag("leaf")], Annotated[All, Tag("all")], Annotated[AnyOf, Tag("any")], Annotated[Not, Tag("not")]],
    Discriminator(_kind),
]
for _model in (All, AnyOf, Not):
    _model.model_rebuild()


@dataclass(frozen=True)
class FieldSpec:
    kind: str
    description: str
    column: Any = None  # SQL expression, for hunting
    exists: Any = None  # wraps a condition on a related table
    either: tuple = ()  # two columns of which one has to match, such as both addresses of a flow


def _bad(message: str, **details) -> AppError:
    return AppError("invalid_condition", message, 422, details or None)


def _scalar(leaf: Leaf, kind: str, value: Any) -> Any:
    wrong = _bad(f"'{leaf.field}' needs a {kind} value for '{leaf.op}'.", field=leaf.field, value=str(value)[:100])
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise wrong
        return value
    if kind == "bool":
        if not isinstance(value, bool):
            raise wrong
        return value
    if not isinstance(value, (str, int)) or isinstance(value, bool) or not 0 < len(str(value)) <= 300 or "\x00" in str(value):
        raise wrong
    if kind == "ip":
        try:
            return str(ipaddress.ip_address(str(value)))
        except ValueError as exc:
            raise wrong from exc
    if kind == "id":
        try:
            return uuid.UUID(str(value))
        except ValueError as exc:
            raise wrong from exc
    if kind == "time":
        try:
            moment = datetime.fromisoformat(str(value))
        except ValueError as exc:
            raise wrong from exc
        if moment.tzinfo is None:
            raise _bad(f"'{leaf.field}' needs a time with an offset, for example 2026-01-31T10:00:00Z.", field=leaf.field)
        return moment
    return str(value)


def operand(leaf: Leaf, kind: str) -> Any:
    """The checked value of a comparison in its Python type."""
    if leaf.op in ("is_missing", "is_present"):
        if leaf.value is not None:
            raise _bad(f"'{leaf.op}' takes no value.", field=leaf.field)
        return None
    if leaf.op in ("in", "not_in", "between"):
        size = len(leaf.value) if isinstance(leaf.value, list) else 0
        if not 1 <= size <= MAX_LIST or (leaf.op == "between" and size != 2):
            raise _bad(f"'{leaf.op}' needs a list of {'two values' if leaf.op == 'between' else f'1 to {MAX_LIST} values'}.", field=leaf.field)
        values = [_scalar(leaf, kind, v) for v in leaf.value]
        if leaf.op == "between" and values[0] > values[1]:
            raise _bad("The first limit of 'between' is larger than the second.", field=leaf.field)
        return values
    if leaf.op in ("in_subnet", "not_in_subnet"):
        try:
            return ipaddress.ip_network(str(leaf.value), strict=False)
        except ValueError as exc:
            raise _bad(f"'{leaf.value}' is not a network such as 10.0.0.0/8.", field=leaf.field) from exc
    return _scalar(leaf, kind, leaf.value)


def leaves(node) -> list[Leaf]:
    if isinstance(node, Leaf):
        return [node]
    children = [node.not_] if isinstance(node, Not) else node.all_ if isinstance(node, All) else node.any_
    return [leaf for child in children for leaf in leaves(child)]


def _depth(node) -> int:
    if isinstance(node, Leaf):
        return 1
    children = [node.not_] if isinstance(node, Not) else node.all_ if isinstance(node, All) else node.any_
    return 1 + max(map(_depth, children))


def validate(node, fields: dict[str, FieldSpec]) -> list[str]:
    """Check fields, operators and values. Returns the fields that are used."""
    if _depth(node) > MAX_DEPTH:
        raise _bad(f"Conditions may be nested at most {MAX_DEPTH} levels deep.")
    found = leaves(node)
    if len(found) > MAX_LEAVES:
        raise _bad(f"At most {MAX_LEAVES} comparisons are allowed.")
    for leaf in found:
        spec = fields.get(leaf.field)
        if spec is None:
            raise _bad(f"Unknown field '{leaf.field}'.", field=leaf.field, allowed=sorted(fields))
        if leaf.op not in OPERATORS[spec.kind]:
            raise _bad(f"'{leaf.op}' cannot be used with '{leaf.field}'.", field=leaf.field, allowed=list(OPERATORS[spec.kind]))
        operand(leaf, spec.kind)
    return list(dict.fromkeys(leaf.field for leaf in found))


# ---------------------------------------------------------------- data frames

def evaluate(node, frame: pd.DataFrame, fields: dict[str, FieldSpec]) -> tuple[np.ndarray, np.ndarray]:
    """Return (certainly true, unknown) for every row."""
    if isinstance(node, Leaf):
        return _evaluate_leaf(node, frame[node.field], fields[node.field].kind)
    if isinstance(node, Not):
        true, unknown = evaluate(node.not_, frame, fields)
        return ~true & ~unknown, unknown
    parts = [evaluate(child, frame, fields) for child in (node.all_ if isinstance(node, All) else node.any_)]
    true, unknown = np.array([p[0] for p in parts]), np.array([p[1] for p in parts])
    if isinstance(node, All):
        result, false = true.all(0), (~true & ~unknown).any(0)
        return result, ~result & ~false
    result = true.any(0)
    return result, ~result & unknown.any(0)


def _evaluate_leaf(leaf: Leaf, column: pd.Series, kind: str) -> tuple[np.ndarray, np.ndarray]:
    missing, value = column.isna().to_numpy(), operand(leaf, kind)
    nothing = np.zeros(len(column), bool)
    if leaf.op == "is_missing":
        return missing, nothing
    if leaf.op == "is_present":
        return ~missing, nothing
    if leaf.op in ("in_subnet", "not_in_subnet"):
        inside = {a: ipaddress.ip_address(a) in value for a in column.dropna().unique()}
        true = column.map(inside).eq(leaf.op == "in_subnet").to_numpy(bool)
    elif leaf.op in ("in", "not_in"):
        true = column.isin(value).to_numpy() ^ (leaf.op == "not_in")
    elif leaf.op == "between":
        true = column.between(*value).to_numpy(bool)
    else:
        known = column[~missing]
        true = nothing.copy()
        compared = {"eq": known.eq, "ne": known.ne, "gt": known.gt, "gte": known.ge, "lt": known.lt, "lte": known.le}[leaf.op](value)
        true[~missing] = compared.to_numpy(bool)
    return true & ~missing, missing


# ---------------------------------------------------------------- SQL

def compile_sql(node, fields: dict[str, FieldSpec]):
    """A SQLAlchemy expression. Every value is a bound parameter."""
    if isinstance(node, Not):
        return not_(compile_sql(node.not_, fields))
    if isinstance(node, All):
        return and_(*(compile_sql(c, fields) for c in node.all_))
    if isinstance(node, AnyOf):
        return or_(*(compile_sql(c, fields) for c in node.any_))
    spec = fields[node.field]
    if spec.exists is None and not spec.either:
        return _sql_leaf(node, spec, spec.column)
    # Several values can belong to one record here. A negative operator means that none of them matches.
    positive = {"ne": "eq", "not_in": "in", "not_in_subnet": "in_subnet", "is_missing": "is_present"}.get(node.op)
    leaf = node.model_copy(update={"op": positive or node.op})
    found = spec.exists(_sql_leaf(leaf, spec, spec.column)) if spec.exists else or_(*(_sql_leaf(leaf, spec, c) for c in spec.either))
    return not_(found) if positive else found


def _sql_leaf(leaf: Leaf, spec: FieldSpec, column):
    value = operand(leaf, spec.kind)
    if leaf.op == "is_missing":
        return column.is_(None)
    if leaf.op == "is_present":
        return column.is_not(None)
    if leaf.op in ("in_subnet", "not_in_subnet"):
        inside = column.op("<<=")(cast(str(value), INET))
        return inside if leaf.op == "in_subnet" else not_(inside)
    if leaf.op == "contains":
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return column.ilike(f"%{escaped}%", escape="\\")
    if leaf.op == "between":
        return column.between(*value)
    if leaf.op == "in":
        return column.in_(value)
    if leaf.op == "not_in":
        return column.not_in(value)
    return {"eq": column.__eq__, "ne": column.__ne__, "gt": column.__gt__, "gte": column.__ge__,
            "lt": column.__lt__, "lte": column.__le__}[leaf.op](value)


def describe_fields(fields: dict[str, FieldSpec]) -> list[dict[str, Any]]:
    return [{"field": n, "type": s.kind, "operators": list(OPERATORS[s.kind]), "description": s.description} for n, s in fields.items()]
