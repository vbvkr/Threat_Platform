"""Streaming dataset profiler.

Every statistic is marked exact (all rows) or sampled (uniform random sample).
Memory is bounded by one batch, the sample, and eight bytes per row for duplicates.
"""

from collections.abc import Callable

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from app.data.fingerprint import fingerprint
from app.data.reader import TabularSource, infer_csv_types, json_value, to_float

PROFILER_VERSION = "1"
SAMPLE_ROWS = 100_000
MAX_DISTINCT = 10_000
MAX_LABEL_VALUES = 200
MAX_CORRELATION_COLUMNS = 100
HIGH_CORRELATION = 0.95
LABEL_NAMES = {
    "label", "labels", "class", "classlabel", "target", "category",
    "attack", "attackcat", "attackcategory", "attacktype", "traffictype",
}

# (rows done, total rows if known, stage). Both are None when a stage has no measurable progress.
Progress = Callable[[int | None, int | None, str], None]


def find_label_columns(names: list[str]) -> list[str]:
    return [n for n in names if "".join(c for c in n.lower() if c.isalnum()) in LABEL_NAMES]


class _Numeric:
    """Exact running statistics over finite values (Chan's parallel variance)."""

    def __init__(self):
        self.null = self.nan = self.pos_inf = self.neg_inf = 0
        self.zeros = self.negatives = self.n = 0
        self.mean = self.m2 = 0.0
        self.low, self.high = np.inf, -np.inf

    def update(self, array: pa.Array) -> None:
        values = to_float(array)
        self.null += array.null_count
        self.nan += int(np.isnan(values).sum()) - array.null_count
        finite = np.isfinite(values)
        if not finite.all():
            self.pos_inf += int(np.isposinf(values).sum())
            self.neg_inf += int(np.isneginf(values).sum())
            values = values[finite]
        n = len(values)
        if not n:
            return
        self.zeros += int((values == 0).sum())
        self.negatives += int((values < 0).sum())
        mean = float(values.mean())
        m2 = float(((values - mean) ** 2).sum())
        delta, total = mean - self.mean, self.n + n
        self.m2 += m2 + delta * delta * self.n * n / total
        self.mean += delta * n / total
        self.n = total
        self.low, self.high = min(self.low, float(values.min())), max(self.high, float(values.max()))

    def result(self) -> dict:
        has = self.n > 0
        return {
            "missing": self.null + self.nan,
            "infinite": self.pos_inf + self.neg_inf,
            "positive_infinite": self.pos_inf,
            "negative_infinite": self.neg_inf,
            "zeros": self.zeros,
            "negatives": self.negatives,
            "min": self.low if has else None,
            "max": self.high if has else None,
            "mean": self.mean if has else None,
            "std": float(np.sqrt(self.m2 / (self.n - 1))) if self.n > 1 else None,
            "constant": has and self.low == self.high and not (self.null + self.nan + self.pos_inf + self.neg_inf),
        }


class _Text:
    def __init__(self):
        self.null, self.counts, self.overflow = 0, {}, False

    def update(self, array: pa.Array) -> None:
        self.null += array.null_count
        if self.overflow:
            return
        for entry in pc.value_counts(array.drop_null()).to_pylist():
            key = json_value(entry["values"])
            self.counts[key] = self.counts.get(key, 0) + entry["counts"]
        self.overflow = len(self.counts) > MAX_DISTINCT

    def result(self) -> dict:
        top = sorted(self.counts.items(), key=lambda kv: (-kv[1], str(kv[0])))[:10]
        return {
            "missing": self.null,
            "distinct": None if self.overflow else len(self.counts),
            "distinct_exceeds": MAX_DISTINCT if self.overflow else None,
            "top_values": None if self.overflow else [{"value": k, "count": v} for k, v in top],
            "constant": not self.overflow and len(self.counts) == 1 and not self.null,
        }


class _Sample:
    """Uniform random sample without knowing the row count: keep the smallest random keys."""

    def __init__(self, size: int, seed: int):
        self.size, self.rng = size, np.random.default_rng(seed)
        self.keys, self.tables, self.threshold, self.held = [], [], np.inf, 0

    def update(self, batch: pa.RecordBatch) -> None:
        keys = self.rng.random(batch.num_rows)
        keep = np.flatnonzero(keys < self.threshold)
        if len(keep):
            self.keys.append(keys[keep])
            self.tables.append(pa.table(batch.take(pa.array(keep))) if len(keep) < len(keys) else pa.table(batch))
            self.held += len(keep)
        if self.held > 2 * self.size:
            self._shrink()

    def _shrink(self) -> None:
        keys, table = np.concatenate(self.keys), pa.concat_tables(self.tables)
        if len(keys) > self.size:
            keep = np.sort(np.argpartition(keys, self.size - 1)[: self.size])
            keys, table = keys[keep], table.take(pa.array(keep))
            self.threshold = float(keys.max())
        self.keys, self.tables, self.held = [keys], [table.combine_chunks()], len(keys)

    def table(self) -> pa.Table:
        self._shrink()
        return self.tables[0]


def profile_source(
    source: TabularSource,
    progress: Progress = lambda *_: None,
    sample_rows: int = SAMPLE_ROWS,
    seed: int = 0,
) -> dict:
    if not source.typed:
        infer_csv_types(source, lambda n: progress(n, None, "Checking column types"))

    stats = {c["name"]: _Numeric() if c["type"] in ("integer", "float") else _Text() for c in source.columns}
    labels = find_label_columns(source.names)
    label_counts: dict[str, dict] = {n: {} for n in labels}
    sample, hashes, rows = _Sample(sample_rows, seed), [], 0

    for batch in source.batches():
        rows += batch.num_rows
        for name, array in zip(batch.schema.names, batch.columns):
            stats[name].update(array)
        for name in labels:
            counts = label_counts[name]
            if len(counts) <= MAX_DISTINCT:
                for entry in pc.value_counts(batch.column(name)).to_pylist():
                    key = json_value(entry["values"])
                    counts[key] = counts.get(key, 0) + entry["counts"]
        hashes.append(fingerprint(batch.columns))
        sample.update(batch)
        progress(rows, source.row_count, "Profiling rows")

    progress(None, None, "Counting duplicates and correlations")
    _, occurrences = np.unique(np.concatenate(hashes), return_counts=True)
    del hashes
    frame = sample.table()
    sampled = frame.num_rows < rows

    columns = []
    for position, column in enumerate(source.columns):
        entry = {"position": position, **column, **stats[column["name"]].result()}
        if column["type"] in ("integer", "float"):
            entry["quantiles"] = _quantiles(to_float(frame[column["name"]].combine_chunks()))
        columns.append(entry)

    return {
        "profiler_version": PROFILER_VERSION,
        "row_count": rows,
        "column_count": len(columns),
        "columns": columns,
        "missing_values": sum(c["missing"] for c in columns),
        "infinite_values": sum(c.get("infinite", 0) for c in columns),
        "duplicates": {
            "redundant_rows": int(rows - len(occurrences)),
            "distinct_rows": int(len(occurrences)),
            "repeated_groups": int((occurrences > 1).sum()),
            "largest_group": int(occurrences.max()),
        },
        "labels": {n: _label_summary(label_counts[n], rows) for n in labels},
        "correlations": _correlations(frame, source),
        "warnings": _warnings(columns, labels, rows) + source.notes,
        "accuracy": {
            "exact": ["row_count", "missing", "infinite", "min", "max", "mean", "std", "duplicates", "labels"],
            "sampled" if sampled else "exact_from_all_rows": ["quantiles", "correlations"],
            "sample_rows": frame.num_rows,
            "sample_seed": seed,
            "duplicates_method": "64-bit row fingerprints",
        },
    }


def _quantiles(values: np.ndarray) -> dict | None:
    values = values[np.isfinite(values)]
    if not len(values):
        return None
    points = [0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99]
    return {f"p{int(p * 100)}": float(v) for p, v in zip(points, np.quantile(values, points))}


def _label_summary(counts: dict, rows: int) -> dict:
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
    return {
        "distinct": len(ordered),
        "truncated": len(ordered) > MAX_LABEL_VALUES,
        "distribution": [
            {"value": k, "count": v, "share": round(v / rows, 8)} for k, v in ordered[:MAX_LABEL_VALUES]
        ],
    }


def _correlations(frame: pa.Table, source: TabularSource) -> dict:
    numeric = [c["name"] for c in source.columns if c["type"] in ("integer", "float")]
    names = numeric[:MAX_CORRELATION_COLUMNS]
    data = pd.DataFrame({n: to_float(frame[n].combine_chunks()) for n in names}).replace([np.inf, -np.inf], np.nan)
    data = data.loc[:, data.nunique() > 1]
    matrix = data.corr(min_periods=30)
    values, kept = matrix.to_numpy(), list(matrix.columns)
    pairs = [
        {"a": kept[i], "b": kept[j], "r": round(float(values[i, j]), 4)}
        for i, j in zip(*np.triu_indices(len(kept), 1))
        if abs(values[i, j]) >= HIGH_CORRELATION
    ]
    pairs.sort(key=lambda p: -abs(p["r"]))
    return {
        "method": "pearson",
        "columns": kept,
        "matrix": [[None if np.isnan(v) else round(float(v), 3) for v in row] for row in values],
        "high_pairs": pairs,
        "high_threshold": HIGH_CORRELATION,
        "omitted_columns": numeric[MAX_CORRELATION_COLUMNS:],
    }


def _warnings(columns: list[dict], labels: list[str], rows: int) -> list[str]:
    found = []
    constant = [c["name"] for c in columns if c["constant"]]
    if constant:
        found.append(f"Constant columns carry no information: {constant}")
    sparse = [c["name"] for c in columns if c["missing"] > rows * 0.5]
    if sparse:
        found.append(f"More than half of the values are missing in: {sparse}")
    if any(c.get("infinite") for c in columns):
        found.append("Infinite values are present and must be handled before modelling.")
    if not labels:
        found.append("No label column was recognised by name, so there is no label distribution.")
    return found
