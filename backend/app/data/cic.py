"""CIC-IDS-Collection knowledge and its data-quality inventory.

Constants describe the local file as inspected. Published figures are kept separate
and are only ever compared with measured values.
"""

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from app.core.errors import AppError
from app.data.fingerprint import fingerprint
from app.data.profiling import Progress, _Sample
from app.data.reader import TabularSource, to_float

PRIMARY_NAME = "CIC-IDS-Collection"
PRIMARY_FILE = "cic-collection.parquet"
DETAILED_LABEL = "Label"
BROAD_LABEL = "ClassLabel"
BENIGN = "Benign"
PUBLISHED = {"records": "about 9.17 million", "detailed_labels": 33, "broad_classes": 8}

# CICFlowMeter closes a flow after 120 seconds, the exact local maximum of Flow Duration.
FLOW_TIMEOUT_US = 120_000_000
MICROSECONDS, BYTES, PACKETS = "microseconds", "bytes", "packets"


def feature_unit(name: str) -> str | None:
    """CICFlowMeter units. They cannot be verified from the values themselves."""
    if name.endswith("Bytes/s"):
        return "bytes/second"
    if name.endswith("Packets/s"):
        return "packets/second"
    if name == "Packet Length Variance":
        return "bytes squared"
    if "IAT" in name or name.startswith(("Active", "Idle")) or name == "Flow Duration":
        return MICROSECONDS
    if "Flag" in name:
        return "flag (0 or 1)"
    if "Length" in name or "Bytes" in name or "Size" in name:
        return BYTES
    if "Packets" in name:
        return PACKETS
    return None


def valid_range(name: str) -> tuple[float, float | None]:
    """Physically possible values. Anything else is an extraction error, not a measurement."""
    if name.startswith("Init "):
        return -1.0, 65_535.0  # -1 is the extractor's "no TCP window observed" marker.
    if feature_unit(name) == MICROSECONDS:
        return 0.0, float(FLOW_TIMEOUT_US)
    if name == "Fwd Seg Size Min":
        return 0.0, 60.0  # A TCP header is at most 60 bytes.
    return 0.0, None


def feature_names(source: TabularSource) -> list[str]:
    names = [n for n in source.names if n not in (DETAILED_LABEL, BROAD_LABEL)]
    if len(names) != len(source.names) - 2:
        raise AppError("labels_missing", "The file has no CIC-IDS-Collection label columns.", 422)
    return names


def duplicate_masks(features: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (conflicting, repeated) row masks.

    conflicting: the same feature vector appears with different labels.
    repeated:    a later copy of a non-conflicting feature vector.
    """
    order = np.argsort(features, kind="stable")
    f, l = features[order], labels[order]
    starts = np.r_[True, f[1:] != f[:-1]]
    group = np.cumsum(starts) - 1
    low = np.minimum.reduceat(l, np.flatnonzero(starts))
    high = np.maximum.reduceat(l, np.flatnonzero(starts))
    conflict_sorted = (low != high)[group]
    conflicting = np.zeros(len(f), bool)
    repeated = np.zeros(len(f), bool)
    conflicting[order] = conflict_sorted
    repeated[order] = ~starts & ~conflict_sorted
    return conflicting, repeated


def encode(batches: list[pa.Array]) -> tuple[np.ndarray, list[str]]:
    encoded = pa.chunked_array(batches).cast(pa.string()).combine_chunks().dictionary_encode()
    names = encoded.dictionary.to_pylist()
    order = sorted(range(len(names)), key=lambda i: names[i])
    remap = np.empty(len(names), np.int16)
    remap[order] = np.arange(len(names))
    return remap[encoded.indices.to_numpy()], [names[i] for i in order]


def build_inventory(source: TabularSource, progress: Progress) -> dict:
    """Exact checks over every row, plus clearly marked sampled shortcut probes."""
    features = feature_names(source)
    ranges = {n: valid_range(n) for n in features}
    below, above = dict.fromkeys(features, 0), dict.fromkeys(features, 0)
    equal_pairs: set[tuple[str, str]] | None = None
    hashes, detailed, broad, bad_masks, rows = [], [], [], [], 0
    sample = _Sample(200_000, seed=0)

    for batch in source.batches():
        arrays = {n: batch.column(n) for n in features}
        values = {n: to_float(a) for n, a in arrays.items()}
        bad = np.zeros(batch.num_rows, bool)
        for name, (low, high) in ranges.items():
            under = values[name] < low
            below[name] += int(under.sum())
            bad |= under
            if high is not None:
                over = values[name] > high
                above[name] += int(over.sum())
                bad |= over
        bad_masks.append(bad)
        if equal_pairs is None:
            equal_pairs = {(a, b) for i, a in enumerate(features) for b in features[i + 1 :]}
        equal_pairs = {(a, b) for a, b in equal_pairs if np.array_equal(values[a], values[b], equal_nan=True)}
        hashes.append(fingerprint(list(arrays.values())))
        detailed.append(batch.column(DETAILED_LABEL))
        broad.append(batch.column(BROAD_LABEL))
        position = pa.array(np.arange(rows, rows + batch.num_rows))
        sample.update(batch.append_column("__row", position))
        rows += batch.num_rows
        progress(rows, source.row_count, "Checking data quality")

    progress(None, None, "Analysing duplicates and label order")
    codes, names = encode(detailed)
    broad_codes, broad_names = encode(broad)
    mapping = pd.crosstab(codes, broad_codes)
    if (mapping.gt(0).sum(axis=1) != 1).any():
        raise AppError("ambiguous_labels", "A detailed label maps to more than one broad class.", 422)
    broad_of = {names[i]: broad_names[mapping.columns[int(np.argmax(r))]] for i, r in zip(mapping.index, mapping.values)}
    conflicting, repeated = duplicate_masks(np.concatenate(hashes), codes)
    invalid = np.concatenate(bad_masks)

    label_rows = []
    for code, name in enumerate(names):
        mask = codes == code
        positions = np.flatnonzero(mask)
        label_rows.append(
            {
                "label": name,
                "class": broad_of[name],
                "count": int(mask.sum()),
                "share": float(mask.mean()),
                "conflicting_rows": int(conflicting[mask].sum()),
                "repeated_rows": int(repeated[mask].sum()),
                "rows_with_impossible_values": int(invalid[mask].sum()),
                "first_row": int(positions[0]),
                "last_row": int(positions[-1]),
                "contiguous_segments": int((np.diff(positions) > 1).sum() + 1),
            }
        )
    progress(None, None, "Probing for shortcuts")
    return {
        "row_count": rows,
        "published_reference": PUBLISHED,
        "feature_count": len(features),
        "labels": label_rows,
        "classes": [
            {"class": n, "count": int((broad_codes == i).sum()), "share": float((broad_codes == i).mean())}
            for i, n in enumerate(broad_names)
        ],
        "features": [
            {
                "name": n,
                "unit": feature_unit(n),
                "valid_min": ranges[n][0],
                "valid_max": ranges[n][1],
                "below_valid_min": below[n],
                "above_valid_max": above[n],
            }
            for n in features
        ],
        "rows_with_impossible_values": int(invalid.sum()),
        "identical_columns": sorted(equal_pairs or []),
        "feature_vectors": {
            "conflicting_label_rows": int(conflicting.sum()),
            "repeated_same_label_rows": int(repeated.sum()),
        },
        "shortcut_probes": shortcut_probes(sample.table(), features, rows),
    }


def shortcut_probes(table: pa.Table, features: list[str], total_rows: int) -> dict:
    """Sampled diagnostics of how much single columns, or capture origin, give away.

    Trees fit on one random half and score the other, so these numbers are
    optimistic upper bounds and are never model results.
    """
    from sklearn.metrics import balanced_accuracy_score
    from sklearn.tree import DecisionTreeClassifier

    x = np.column_stack([to_float(table[n].combine_chunks()) for n in features]).astype(np.float32)
    y = np.asarray(table[BROAD_LABEL].to_pylist())
    half = np.random.default_rng(0).permutation(len(y))
    fit, score = half[: len(y) // 2], half[len(y) // 2 :]

    def probe(data, target, train, test, depth):
        tree = DecisionTreeClassifier(max_depth=depth, class_weight="balanced", random_state=0)
        tree.fit(data[train], target[train])
        return round(float(balanced_accuracy_score(target[test], tree.predict(data[test]))), 4)

    by_class = [{"feature": n, "balanced_accuracy": probe(x[:, [i]], y, fit, score, 5)} for i, n in enumerate(features)]

    # Benign rows only: if position in the file is predictable, features encode the capture.
    benign = np.flatnonzero(y == BENIGN)
    segment = table["__row"].to_numpy() * 10 // total_rows
    b_fit, b_score = benign[::2], benign[1::2]
    by_origin = [
        {"feature": n, "balanced_accuracy": probe(x[:, [i]], segment, b_fit, b_score, 5)} for i, n in enumerate(features)
    ]
    rank = lambda items: sorted(items, key=lambda r: -r["balanced_accuracy"])[:15]  # noqa: E731
    return {
        "basis": f"sampled ({len(y):,} rows)",
        "class_chance_level": round(1 / len(set(y)), 4),
        "single_feature_class": rank(by_class),
        "origin_chance_level": 0.1,
        "origin_target": "which tenth of the file a benign row came from",
        "single_feature_origin": rank(by_origin),
        "all_features_origin": probe(x, segment, b_fit, b_score, 14),
    }
