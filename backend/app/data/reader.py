"""Streaming CSV and Parquet readers with bounded memory.

Files are untrusted. Nothing here evaluates content, and every reader yields
record batches so the whole file is never held in memory.
"""

import csv
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from app.core.errors import AppError

FORMATS = {".csv": "csv", ".parquet": "parquet"}
BATCH_ROWS = 65_536
CSV_BLOCK = 4 * 1024 * 1024
MAX_HEADER_BYTES = 1024 * 1024
NULL_STRINGS = ["", "NA", "N/A", "#N/A", "NULL", "null", "None", "nan", "NaN", "NAN"]


@dataclass
class ReadLimits:
    max_columns: int = 512
    max_rows: int = 10_000_000
    max_uncompressed_bytes: int = 16 * 1024**3


@dataclass
class TabularSource:
    """A readable file. `columns` uses safe unique names; types are integer, float, string or other."""

    path: Path
    format: str
    columns: list[dict[str, Any]]
    row_count: int | None  # Known up front only for Parquet.
    read_options: dict[str, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    limits: ReadLimits = field(default_factory=ReadLimits)

    @property
    def names(self) -> list[str]:
        return [c["name"] for c in self.columns]

    @property
    def typed(self) -> bool:
        return all(c["type"] for c in self.columns)

    def batches(self, columns: list[str] | None = None, batch_rows: int = BATCH_ROWS) -> Iterator[pa.RecordBatch]:
        wanted = columns or self.names
        unknown = set(wanted) - set(self.names)
        if unknown:
            raise AppError("unknown_columns", f"Unknown columns: {sorted(unknown)}", 422)
        reader = self._parquet_batches if self.format == "parquet" else self._csv_batches
        seen = 0
        for batch in reader(wanted, batch_rows):
            seen += batch.num_rows
            if seen > self.limits.max_rows:
                raise AppError("too_many_rows", f"The file exceeds the {self.limits.max_rows:,} row limit.", 413)
            if batch.num_rows:
                yield batch

    def _parquet_batches(self, wanted: list[str], batch_rows: int) -> Iterator[pa.RecordBatch]:
        # A buffered stream keeps memory flat even when the file is a single huge row group.
        source_names = {c["name"]: c["source_name"] for c in self.columns}
        try:
            with pa.OSFile(str(self.path)) as handle:
                file = pq.ParquetFile(handle, buffer_size=1024 * 1024)
                for batch in file.iter_batches(batch_rows, columns=[source_names[n] for n in wanted]):
                    by_name = dict(zip(batch.schema.names, batch.columns))
                    arrays = [_simplify(by_name[source_names[n]]) for n in wanted]
                    yield pa.RecordBatch.from_arrays(arrays, names=wanted)
        except (pa.ArrowException, OSError) as exc:
            raise invalid_file("parquet", exc) from exc

    def _csv_batches(self, wanted: list[str], batch_rows: int) -> Iterator[pa.RecordBatch]:
        arrow_types = {"integer": pa.int64(), "float": pa.float64(), "string": pa.string(), None: pa.string()}
        types = {c["name"]: arrow_types[c["type"]] for c in self.columns}
        try:
            with pacsv.open_csv(
                self.path,
                read_options=pacsv.ReadOptions(
                    column_names=self.names, skip_rows=1, block_size=CSV_BLOCK, use_threads=False
                ),
                parse_options=pacsv.ParseOptions(delimiter=self.read_options["delimiter"]),
                convert_options=pacsv.ConvertOptions(
                    column_types=types, include_columns=wanted, null_values=NULL_STRINGS, strings_can_be_null=True
                ),
            ) as reader:
                for block in reader:
                    for start in range(0, block.num_rows, batch_rows):
                        yield block.slice(start, batch_rows)
        except pa.ArrowException as exc:
            raise invalid_file("csv", exc) from exc


def invalid_file(fmt: str, exc: Exception) -> AppError:
    return AppError(f"invalid_{fmt}", f"The {fmt.upper()} file could not be read: {str(exc)[:300]}", 422)


def _simplify(array: pa.Array) -> pa.Array:
    """Map Parquet-only encodings onto plain arrays."""
    if pa.types.is_dictionary(array.type):
        array = array.dictionary_decode()
    if pa.types.is_decimal(array.type) or pa.types.is_float16(array.type):
        return array.cast(pa.float64())
    if pa.types.is_boolean(array.type) or pa.types.is_large_string(array.type) or _is_string_view(array.type):
        return array.cast(pa.string())
    return array


def _is_string_view(kind: pa.DataType) -> bool:
    return pa.types.is_string_view(kind)


def simple_type(kind: pa.DataType) -> str:
    if pa.types.is_dictionary(kind):
        kind = kind.value_type
    if pa.types.is_integer(kind):
        return "integer"
    if pa.types.is_floating(kind) or pa.types.is_decimal(kind):
        return "float"
    if pa.types.is_boolean(kind) or pa.types.is_string(kind) or pa.types.is_large_string(kind) or _is_string_view(kind):
        return "string"
    return "other"


def _unique_names(raw: list[str]) -> tuple[list[str], list[str]]:
    """Trim names and number repeats, as CIC CSV exports repeat a column name."""
    names, notes, used = [], [], set()
    for index, source in enumerate(raw):
        base = source.strip() or f"column_{index + 1}"
        name, n = base, 0
        while name in used:
            n += 1
            name = f"{base}.{n}"
        if not source.strip():
            notes.append(f"Column {index + 1} has no name; it is shown as '{name}'.")
        elif n:
            notes.append(f"Column name '{base}' is repeated; this copy is shown as '{name}'.")
        used.add(name)
        names.append(name)
    return names, notes


def open_source(
    path: Path,
    fmt: str,
    limits: ReadLimits | None = None,
    columns: list[dict[str, Any]] | None = None,
    read_options: dict[str, Any] | None = None,
) -> TabularSource:
    """Validate structure cheaply and return a source. Saved CSV types can be supplied."""
    limits = limits or ReadLimits()
    source = _open_parquet(path, limits) if fmt == "parquet" else _open_csv(path, limits, read_options)
    if columns and fmt == "csv" and [c["name"] for c in columns] == source.names:
        source.columns = columns
    if len(source.columns) > limits.max_columns:
        raise AppError("too_many_columns", f"The file has more than {limits.max_columns} columns.", 413)
    return source


def _open_parquet(path: Path, limits: ReadLimits) -> TabularSource:
    try:
        # Own the handle: PyArrow leaves it open when a corrupt file is rejected,
        # and Windows cannot delete open files.
        with pa.OSFile(str(path)) as handle:
            file = pq.ParquetFile(handle)
            schema, meta = file.schema_arrow, file.metadata
    except (pa.ArrowException, OSError) as exc:
        raise invalid_file("parquet", exc) from exc
    if meta.num_rows == 0 or not schema.names:
        raise AppError("empty_file", "The Parquet file contains no data rows.", 422)
    if meta.num_rows > limits.max_rows:
        raise AppError("too_many_rows", f"The file exceeds the {limits.max_rows:,} row limit.", 413)
    uncompressed = sum(meta.row_group(i).total_byte_size for i in range(meta.num_row_groups))
    if uncompressed > limits.max_uncompressed_bytes:
        raise AppError("too_large_uncompressed", "The Parquet file expands beyond the configured limit.", 413)
    if len(set(schema.names)) != len(schema.names):
        raise AppError("duplicate_columns", "The Parquet file repeats a column name.", 422)
    nested = [f.name for f in schema if pa.types.is_nested(f.type)]
    if nested:
        raise AppError("nested_columns", f"Nested columns are not supported: {nested[:10]}", 422)
    names, notes = _unique_names(schema.names)
    columns = [
        {"name": n, "source_name": f.name, "type": simple_type(f.type), "storage_type": str(f.type)}
        for n, f in zip(names, schema)
    ]
    return TabularSource(path, "parquet", columns, meta.num_rows, {"row_groups": meta.num_row_groups}, notes, limits)


def _open_csv(path: Path, limits: ReadLimits, read_options: dict[str, Any] | None) -> TabularSource:
    with open(path, "rb") as handle:
        head = handle.read(MAX_HEADER_BYTES)
    if not head.strip():
        raise AppError("empty_file", "The CSV file is empty.", 422)
    if b"\x00" in head:
        raise AppError("invalid_csv", "The file contains binary data and is not a text CSV.", 422)
    first, newline, rest = head.partition(b"\n")
    if not newline and len(head) == MAX_HEADER_BYTES:
        raise AppError("invalid_csv", "The CSV header is too long.", 422)
    try:
        header = first.decode("utf-8-sig").rstrip("\r")
    except UnicodeDecodeError as exc:
        raise AppError("invalid_encoding", "The CSV file must use UTF-8 encoding.", 422) from exc
    if not header.strip():
        raise AppError("invalid_csv", "The first line must contain column names.", 422)
    if header.count('"') % 2:
        raise AppError("invalid_csv", "Column names may not contain line breaks.", 422)
    if not rest.strip() and len(head) < MAX_HEADER_BYTES:
        raise AppError("empty_file", "The CSV contains column names but no data rows.", 422)
    delimiter = (read_options or {}).get("delimiter") or max(",;\t|", key=header.count)
    raw = next(csv.reader([header], delimiter=delimiter))
    names, notes = _unique_names(raw)
    columns = [{"name": n, "source_name": s, "type": None, "storage_type": "text"} for n, s in zip(names, raw)]
    return TabularSource(path, "csv", columns, None, {"delimiter": delimiter}, notes, limits)


def infer_csv_types(source: TabularSource, progress: Callable[[int], None] | None = None) -> int:
    """Set exact column types by checking every value. Returns the row count.

    Types move one way, integer -> float -> string, so a late text value cannot
    break a later typed read.
    """
    kinds = dict.fromkeys(source.names, "integer")
    has_values = dict.fromkeys(source.names, False)
    for column in source.columns:
        column["type"] = None
    rows = 0
    for batch in source.batches():
        rows += batch.num_rows
        for name, array in zip(batch.schema.names, batch.columns):
            if kinds[name] == "string" or array.null_count == len(array):
                continue
            has_values[name] = True
            trimmed = pc.utf8_trim_whitespace(array)
            if kinds[name] == "integer" and not _casts(trimmed, pa.int64()):
                kinds[name] = "float"
            if kinds[name] == "float" and not _casts(trimmed, pa.float64()):
                kinds[name] = "string"
        if progress:
            progress(rows)
    if rows == 0:
        raise AppError("empty_file", "The CSV contains no data rows.", 422)
    for column in source.columns:
        column["type"] = kinds[column["name"]] if has_values[column["name"]] else "string"
    source.row_count = rows
    return rows


def _casts(array: pa.Array, kind: pa.DataType) -> bool:
    try:
        pc.cast(array, kind)
        return True
    except pa.ArrowInvalid:
        return False


def to_float(array: pa.Array) -> np.ndarray:
    """Numeric Arrow array to float64, with nulls as NaN."""
    return array.cast(pa.float64(), safe=False).to_numpy(zero_copy_only=False)


def json_value(value: Any) -> Any:
    """Represent a cell faithfully in JSON, which has no NaN or infinity."""
    if isinstance(value, (np.generic,)):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        return value[:64].hex()
    if isinstance(value, str) and len(value) > 500:
        return value[:500] + "…"
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def preview(source: TabularSource, offset: int, limit: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    position = 0
    batch_rows = max(1024, limit) if offset == 0 else BATCH_ROWS
    for batch in source.batches(batch_rows=batch_rows):
        start = max(0, offset - position)
        if start < batch.num_rows:
            for record in batch.slice(start, limit - len(rows)).to_pylist():
                rows.append({k: json_value(v) for k, v in record.items()})
        position += batch.num_rows
        if len(rows) >= limit:
            break
    return rows
