"""Writes docs/API_REFERENCE.md from the application's own OpenAPI description: python -m app.api_reference

`--openapi <file>` writes the description itself instead. The web interface generates its types from it.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from app.core.config import PROJECT_ROOT
from app.core.storage import write_text_atomic

TARGET = PROJECT_ROOT / "docs" / "API_REFERENCE.md"
INTRO = """# API reference

Generated from the running code by `python -m app.api_reference`. Do not edit by hand.

- `*` marks a required parameter or field. `| null` means that the value can be missing, and the description says why.
- Answers of type `Page[...]` are `{items, total, page, page_size, pages}`. They accept `page`, `page_size` (at most 200), `sort` and `order`. An unknown
  `sort` is answered with code `invalid_sort` and the allowed columns in `details.allowed`.
- Every error returns `{"error": {"code", "message", "details", "request_id"}}`. Show `message`; decide by `code`.
- Answers of type `object` have no fixed schema here. `API_EXAMPLES.md` shows recorded answers of them.
- Times are UTC in ISO 8601. Time parameters need an offset, for example `2026-01-31T10:00:00Z`.
"""


def type_name(schema: dict[str, Any] | None) -> str:
    if not schema:
        return "any"
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return f"[{name}](#{name.lower()})"
    for key in ("anyOf", "oneOf"):
        if key in schema:
            return " \\| ".join(dict.fromkeys(type_name(s) for s in schema[key]))
    if "allOf" in schema:
        return " & ".join(type_name(s) for s in schema["allOf"])
    if "const" in schema:
        return f"`{schema['const']}`"
    if "enum" in schema:
        return " \\| ".join(f"`{v}`" for v in schema["enum"])
    kind = schema.get("type", "any")
    if kind == "array":
        return f"list of {type_name(schema.get('items'))}"
    if kind == "object" and isinstance(schema.get("additionalProperties"), dict) and schema["additionalProperties"]:
        return f"object of {type_name(schema['additionalProperties'])}"
    return f"{kind} ({schema['format']})" if schema.get("format") else kind


def notes(schema: dict[str, Any], description: str = "") -> str:
    parts = [schema.get("description") or description]
    limits = {"minimum": "min", "exclusiveMinimum": "above", "maximum": "max", "maxLength": "max length", "minItems": "min items", "maxItems": "max items"}
    # An optional value carries its limits in the part that is not null.
    for part in (schema, *schema.get("anyOf", [])):
        parts += [f"{text} {part[key]}" for key, text in limits.items() if key in part]
    if schema.get("default") is not None:
        parts.append(f"default `{schema['default']}`")
    return "; ".join(p for p in parts if p).replace("\n", " ").replace("|", "\\|")


def operation(method: str, path: str, item: dict[str, Any]) -> list[str]:
    lines = [f"### `{method.upper()} {path}`", "", item.get("summary", "") + "."]
    if item.get("description"):
        lines += ["", " ".join(item["description"].split())]
    if item.get("parameters"):
        lines += ["", "| Parameter | In | Type | Notes |", "| --- | --- | --- | --- |"]
        for p in item["parameters"]:
            lines.append(f"| `{p['name']}`{'*' if p.get('required') else ''} | {p['in']} | {type_name(p['schema'])} | {notes(p['schema'], p.get('description', ''))} |")
    for media, body in item.get("requestBody", {}).get("content", {}).items():
        lines += ["", f"Body ({media}): {type_name(body.get('schema'))}"]
    for status, answer in item["responses"].items():
        if status.startswith("2"):
            content = answer.get("content", {})
            lines += ["", f"Returns {status}: " + (", ".join(type_name(c.get("schema")) for c in content.values()) if content else "no JSON content (empty answer or file)")]
    return [*lines, ""]


def schema_section(name: str, schema: dict[str, Any]) -> list[str]:
    lines = [f"### {name}", ""]
    if schema.get("description"):
        lines += [" ".join(schema["description"].split()), ""]
    if "properties" not in schema:
        return [*lines, type_name(schema), ""]
    required = set(schema.get("required", []))
    lines += ["| Field | Type | Notes |", "| --- | --- | --- |"]
    lines += [f"| `{n}`{'*' if n in required else ''} | {type_name(p)} | {notes(p)} |" for n, p in schema["properties"].items()]
    return [*lines, ""]


def build() -> str:
    from app.main import app

    spec = app.openapi()
    sections: dict[str, list[str]] = {}
    for path, methods in spec["paths"].items():
        for method, item in methods.items():
            sections.setdefault(item.get("tags", ["Other"])[0], []).extend(operation(method, path, item))
    lines = [INTRO]
    for tag, content in sections.items():
        lines += [f"## {tag}", "", *content]
    lines += ["## WebSocket", "", "### `/api/v1/monitoring/sessions/{session_id}/updates?after=<flow id>`", "",
              "Pushes `{type: \"update\", session, completed_flows, more_flows_waiting}` about once a second until the session ends. `after` resumes after a flow id.",
              "Close codes: 1008 for an origin that is not allowed, 4404 for an unknown session.", "", "## Schemas", ""]
    for name, schema in sorted(spec["components"]["schemas"].items()):
        lines += schema_section(name, schema)
    return "\n".join(lines).rstrip() + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openapi", type=Path, help="write the OpenAPI description to this file instead")
    target = parser.parse_args().openapi
    if target:
        from app.main import app

        write_text_atomic(target, json.dumps(app.openapi(), indent=1, sort_keys=True) + "\n")
    else:
        write_text_atomic(TARGET, build())
    print(f"Wrote {target or TARGET}")
