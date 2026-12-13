"""Reproducible, leakage-aware train / validation / test splits.

Strategy "label_blocked": the file keeps long contiguous capture segments but has no
source column. Each label's rows are cut, in file order, into contiguous chunks and whole
chunks are assigned to a split, so flows recorded next to each other stay together and
every label with at least three rows reaches every split.

Exact feature vectors never cross splits. Near-duplicates do: attack floods repeat almost
the same flow throughout a capture, and blocking does not change that. Held-out rows that
nearly match a training row are therefore flagged in the manifest, so metrics can be
reported both for the whole test set and for its novel rows.
"""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from app.core.errors import AppError
from app.core.storage import write_text_atomic
from app.data.cic import duplicate_masks, encode
from app.data.fingerprint import fingerprint
from app.data.preprocessing import FittedPreprocessor, PreprocessingConfig, clean_features
from app.data.profiling import Progress
from app.data.reader import TabularSource

STRATEGY = "label_blocked"
SPLITS = ("train", "validation", "test")
MANIFEST = "manifest.parquet"


def allocate_rows(counts: dict[str, int], target: int | None, benign: str, benign_share: float) -> dict[str, int]:
    """Choose rows per label: rare labels are kept whole and common ones share a cap."""
    total = sum(counts.values())
    if target is None or target >= total:
        return dict(counts)
    attacks = {k: v for k, v in counts.items() if k != benign}
    if benign not in counts or not attacks:
        return _fill(counts, target)
    attack_total = sum(attacks.values())
    benign_rows = min(counts[benign], round(target * benign_share))
    attack_rows = min(attack_total, target - benign_rows)
    benign_rows = min(counts[benign], target - attack_rows)
    return {**_fill(attacks, attack_rows), benign: benign_rows}


def _fill(counts: dict[str, int], target: int) -> dict[str, int]:
    """Water-filling: raise one common cap until the target is used."""
    result, remaining, left = {}, target, len(counts)
    for name, count in sorted(counts.items(), key=lambda kv: (kv[1], kv[0])):
        result[name] = min(count, remaining // left)
        remaining -= result[name]
        left -= 1
    return result


def assign_splits(codes: np.ndarray, eligible: np.ndarray, config: PreprocessingConfig, n_labels: int) -> np.ndarray:
    """Return 0, 1 or 2 per row (train, validation, test) and -1 for ineligible rows."""
    result = np.full(len(codes), -1, np.int8)
    for code in range(n_labels):
        rows = np.flatnonzero((codes == code) & eligible)
        if not len(rows):
            continue
        size = max(1, min(config.chunk_rows, len(rows) // config.min_chunks_per_label))
        chunk = np.arange(len(rows)) // size
        n = int(chunk[-1]) + 1
        assignment = np.zeros(n, np.int8)
        if n >= 3:
            # Seeded per label, so adding a label never changes the others.
            order = np.random.default_rng([config.seed, code]).permutation(n)
            n_test = max(1, round(n * config.ratios.test))
            n_validation = max(1, round(n * config.ratios.validation))
            assignment[order[:n_test]] = 2
            assignment[order[n_test : n_test + n_validation]] = 1
        result[rows] = assignment[chunk]
    return result


def sample_rows(codes, splits, allocation, names, seed) -> np.ndarray:
    """Pick rows uniformly inside each (label, split) cell at one rate per label."""
    chosen = np.zeros(len(codes), bool)
    for code, name in enumerate(names):
        available = int(((codes == code) & (splits >= 0)).sum())
        if not available:
            continue
        rate = min(1.0, allocation[name] / available)
        for split in range(3):
            rows = np.flatnonzero((codes == code) & (splits == split))
            take = len(rows) if rate >= 1 else min(len(rows), max(1, round(len(rows) * rate)))
            if take and len(rows):
                picker = np.random.default_rng([seed, 1, code, split])
                chosen[picker.choice(rows, take, replace=False)] = True
    return chosen


def content_digest(rows: np.ndarray, splits: np.ndarray) -> str:
    """Identity of a split: which source row went where, independent of file encoding."""
    digest = hashlib.sha256(rows.astype("<i8").tobytes())
    digest.update(splits.astype("<i1").tobytes())
    return digest.hexdigest()


def build_split(
    source: TabularSource,
    config: PreprocessingConfig,
    output: Path,
    source_sha256: str,
    progress: Progress = lambda *_: None,
) -> tuple[FittedPreprocessor, dict]:
    """Write the manifest, the three data files and the fitted preprocessor to `output`."""
    excluded = {config.label_column, config.class_column}
    if config.label_column not in source.names or (config.class_column and config.class_column not in source.names):
        raise AppError("labels_missing", "The configured label columns are not in the dataset.", 422)
    features = [c["name"] for c in source.columns if c["name"] not in excluded and c["type"] in ("integer", "float")]
    skipped = [c["name"] for c in source.columns if c["name"] not in excluded and c["name"] not in features]
    if not features:
        raise AppError("no_features", "The dataset has no numeric feature columns.", 422)

    hashes, labels, classes, rows = [], [], [], 0
    total = source.row_count * 2 if source.row_count else None
    for batch in source.batches():
        hashes.append(fingerprint([batch.column(n) for n in features]))
        labels.append(batch.column(config.label_column))
        if config.class_column:
            classes.append(batch.column(config.class_column))
        rows += batch.num_rows
        progress(rows, total, "Fingerprinting rows")

    if any(a.null_count for a in labels):
        raise AppError("missing_labels", "Some rows have no label.", 422)
    hashes = np.concatenate(hashes)
    codes, names = encode(labels)
    class_of = _class_mapping(codes, names, classes, config)

    conflicting, repeated = duplicate_masks(hashes, codes)
    eligible = np.ones(len(codes), bool)
    if config.drop_conflicting_rows:
        eligible &= ~conflicting
    if config.drop_repeated_rows:
        eligible &= ~repeated

    splits = assign_splits(codes, eligible, config, len(names))
    counts = {n: int(((codes == i) & eligible).sum()) for i, n in enumerate(names)}
    allocation = allocate_rows(counts, config.target_rows, config.benign_label, config.benign_share)
    chosen = np.flatnonzero(sample_rows(codes, splits, allocation, names, config.seed))
    chosen_splits = splits[chosen]
    if min(np.bincount(chosen_splits, minlength=3)) == 0:
        raise AppError("split_too_small", "The dataset is too small to fill every split.", 422)

    output.mkdir(parents=True, exist_ok=False)
    files = _write_data(source, config, features, chosen, chosen_splits, class_of, output, rows, total, progress)

    progress(None, None, "Fitting preprocessing on the training split")
    train = pq.read_table(output / "train.parquet", columns=features).to_pandas()
    fitted = FittedPreprocessor.fit(train, config)
    del train
    write_text_atomic(output / "preprocessor.json", fitted.model_dump_json(indent=2))

    near = near_duplicate_flags(output, fitted.features)
    flags = np.zeros(len(chosen), bool)
    for index, split in enumerate(SPLITS):
        if split in near:
            flags[chosen_splits == index] = near[split]

    digest = content_digest(chosen, chosen_splits)
    manifest = pa.table(
        {
            "source_row": pa.array(chosen, pa.int64()),
            "split": pa.array(chosen_splits, pa.int8()),
            "label": pa.array([names[c] for c in codes[chosen]]).dictionary_encode(),
            "feature_hash": pa.array(hashes[chosen], pa.uint64()),
            "near_duplicate_of_train": pa.array(flags),
        }
    ).replace_schema_metadata(
        {
            "strategy": STRATEGY,
            "split_codes": json.dumps(dict(enumerate(SPLITS))),
            "source_sha256": source_sha256,
            "config_hash": config.content_hash(),
            "content_sha256": digest,
        }
    )
    pq.write_table(manifest, output / MANIFEST, compression="zstd")

    cell = lambda code, split: int(((codes[chosen] == code) & (chosen_splits == split)).sum())  # noqa: E731
    available = lambda code, split: int(((codes == code) & (splits == split)).sum())  # noqa: E731
    summary = {
        "strategy": STRATEGY,
        "seed": config.seed,
        "source_rows": rows,
        "source_sha256": source_sha256,
        "content_sha256": digest,
        "removed_rows": {
            "conflicting_labels": int(conflicting.sum()) if config.drop_conflicting_rows else 0,
            "repeated": int(repeated.sum()) if config.drop_repeated_rows else 0,
        },
        "rows": {s: int((chosen_splits == i).sum()) for i, s in enumerate(SPLITS)},
        "labels": [
            {
                "label": name,
                "class": class_of[name],
                "eligible_rows": counts[name],
                **{s: cell(code, i) for i, s in enumerate(SPLITS)},
                # Needed to reweight metrics back to the natural class balance.
                "available": {s: available(code, i) for i, s in enumerate(SPLITS)},
                "test_novel": int(((codes[chosen] == code) & (chosen_splits == 2) & ~flags).sum()),
            }
            for code, name in enumerate(names)
        ],
        "features": fitted.features,
        "dropped_features": fitted.dropped,
        "ignored_non_numeric_columns": skipped,
        "near_duplicates": {
            "definition": "equal to a training row after rounding every feature to 3 significant digits",
            **{s: round(float(near[s].mean()), 6) for s in near},
        },
        "files": files,
    }
    missing = [r["label"] for r in summary["labels"] if min(r[s] for s in SPLITS) == 0]
    summary["labels_missing_from_a_split"] = missing
    return fitted, summary


def _class_mapping(codes, names, classes, config: PreprocessingConfig) -> dict[str, str]:
    if not config.class_column:
        unmapped = [n for n in names if config.label_map and n not in config.label_map]
        if unmapped:
            raise AppError("unmapped_labels", f"Labels missing from label_map: {unmapped}", 422)
        return {n: config.label_map.get(n, n) for n in names}
    class_codes, class_names = encode(classes)
    pairs = np.unique(np.column_stack([codes, class_codes]), axis=0)
    if len(pairs) != len(names):
        raise AppError("ambiguous_labels", "A detailed label maps to more than one class.", 422)
    return {names[a]: class_names[b] for a, b in pairs}


def _write_data(source, config, features, chosen, chosen_splits, class_of, output, done, total, progress) -> dict:
    class_name = config.class_column or "ClassLabel"
    schema = pa.schema(
        [(n, pa.float64()) for n in features]
        + [(config.label_column, pa.string()), (class_name, pa.string()), ("source_row", pa.int64())]
    )
    writers = {s: pq.ParquetWriter(output / f"{s}.parquet", schema, compression="zstd") for s in SPLITS}
    position = 0
    try:
        for batch in source.batches(columns=[*features, config.label_column]):
            low, high = np.searchsorted(chosen, [position, position + batch.num_rows])
            if high > low:
                local = chosen[low:high] - position
                picked = batch.take(pa.array(local))
                cleaned = clean_features(picked.select(features).to_pandas(), config)
                cleaned[config.label_column] = picked.column(config.label_column).cast(pa.string()).to_pylist()
                cleaned[class_name] = cleaned[config.label_column].map(class_of)
                cleaned["source_row"] = chosen[low:high]
                for index, split in enumerate(SPLITS):
                    part = cleaned[chosen_splits[low:high] == index]
                    if len(part):
                        writers[split].write_table(pa.Table.from_pandas(part, schema, preserve_index=False))
            position += batch.num_rows
            progress(done + position, total, "Writing split data")
    finally:
        for writer in writers.values():
            writer.close()
    return {s: f"{s}.parquet" for s in SPLITS}


def near_duplicate_flags(folder: Path, features: list[str]) -> dict[str, np.ndarray]:
    """Held-out rows that equal a training row after rounding to 3 significant digits."""

    def rounded(split: str) -> np.ndarray:
        frame = pq.read_table(folder / f"{split}.parquet", columns=features).to_pandas()
        values = frame.to_numpy(dtype=np.float64)
        with np.errstate(divide="ignore", invalid="ignore"):
            scale = 10.0 ** (2 - np.floor(np.log10(np.abs(values))))
            values = np.where(values == 0, 0.0, np.round(values * scale) / scale)
        return pd.util.hash_pandas_object(pd.DataFrame(values), index=False).to_numpy()

    train = np.unique(rounded("train"))
    return {s: np.isin(rounded(s), train) for s in ("validation", "test")}


def verify_split(folder: Path) -> dict:
    """Re-check a stored split from its files alone."""
    manifest = pq.read_table(folder / MANIFEST)
    metadata = {k.decode(): v.decode() for k, v in (manifest.schema.metadata or {}).items()}
    rows, splits = manifest["source_row"].to_numpy(), manifest["split"].to_numpy()
    hashes = manifest["feature_hash"].to_numpy()
    groups = [set(hashes[splits == i].tolist()) for i in range(3)]
    stored = {}
    for index, name in enumerate(SPLITS):
        saved = pq.read_table(folder / f"{name}.parquet", columns=["source_row"])["source_row"].to_numpy()
        stored[name] = bool(np.array_equal(saved, rows[splits == index]))
    checks = {
        "content_hash_matches": content_digest(rows, splits) == metadata["content_sha256"],
        "source_rows_unique": len(np.unique(rows)) == len(rows),
        "no_shared_feature_vectors": not (groups[0] & groups[1] or groups[0] & groups[2] or groups[1] & groups[2]),
        "data_files_match_manifest": all(stored.values()),
    }
    return {"valid": all(checks.values()), "checks": checks, "content_sha256": metadata["content_sha256"]}
