"""Loading saved splits for training and evaluation."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sqlalchemy.orm import Session

from app.core import storage
from app.core.errors import AppError, NotFound
from app.data.preprocessing import FittedPreprocessor
from app.data.splitting import MANIFEST, SPLITS
from app.models import DatasetSplit, DatasetVersion, StoredFile

BINARY = ("Attack", "Benign")


@dataclass
class SplitInfo:
    """Plain values of a split, usable after the database session has closed."""

    id: str
    folder: Path
    summary: dict
    dataset_version_id: str
    preprocessor: FittedPreprocessor

    @property
    def config(self):
        return self.preprocessor.config

    @property
    def label_column(self) -> str:
        return self.config.label_column

    @property
    def benign(self) -> str:
        return self.config.benign_label

    def mapping(self, target: str) -> dict[str, str]:
        """Detailed label -> the class a model with this target predicts."""
        rows = self.summary["labels"]
        if target == "label":
            return {r["label"]: r["label"] for r in rows}
        if target == "class":
            return {r["label"]: r["class"] for r in rows}
        return {r["label"]: "Benign" if r["label"] == self.benign else "Attack" for r in rows}

    def benign_class(self, target: str) -> str:
        return self.mapping(target).get(self.benign, "Benign")

    def natural_weights(self, labels: np.ndarray, split: str) -> np.ndarray:
        """Weight per row that undoes the sampling of each label."""
        rate = {r["label"]: r["available"][split] / r[split] for r in self.summary["labels"] if r[split]}
        return pd.Series(labels).map(rate).to_numpy(float)


def load_split_info(session: Session, split_id, primary_only: bool = True) -> SplitInfo:
    split = session.get(DatasetSplit, split_id)
    if split is None:
        raise NotFound("Split", split_id)
    version = session.get(DatasetVersion, split.dataset_version_id)
    if primary_only and version.dataset.kind != "primary":
        raise AppError("not_primary", "Models are trained on CIC-IDS-Collection splits only.", 422)
    file = session.get(StoredFile, split.manifest_file_id)
    folder = storage.resolve(file.area, file.relative_path).parent
    if not (folder / MANIFEST).is_file():
        raise AppError("file_missing", "The files of this split are missing from disk.", 410)
    fitted = FittedPreprocessor.model_validate_json((folder / "preprocessor.json").read_text("utf-8"))
    return SplitInfo(str(split.id), folder, split.summary, str(version.id), fitted)


def load_rows(info: SplitInfo, split: str, features: list[str] | None = None) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Return (raw features, detailed labels, source rows) of one part of a split."""
    columns = features or info.preprocessor.features
    table = pq.read_table(info.folder / f"{split}.parquet", columns=[*columns, info.label_column, "source_row"])
    labels = table[info.label_column].to_numpy()
    rows = table["source_row"].to_numpy()
    return table.select(columns).to_pandas(), labels.astype(str), rows


def near_duplicates(info: SplitInfo, split: str) -> np.ndarray:
    table = pq.read_table(info.folder / MANIFEST, columns=["split", "near_duplicate_of_train"])
    return table["near_duplicate_of_train"].to_numpy()[table["split"].to_numpy() == SPLITS.index(split)]


def subsample(labels: np.ndarray, rows: int | None, seed: int, floor: int = 50) -> np.ndarray:
    """Row positions of a stratified subset that keeps at least `floor` rows of every label."""
    if rows is None or rows >= len(labels):
        return np.arange(len(labels))
    rng, chosen = np.random.default_rng(seed), []
    for label in np.unique(labels):
        positions = np.flatnonzero(labels == label)
        take = min(len(positions), max(floor, round(len(positions) * rows / len(labels))))
        chosen.append(rng.choice(positions, take, replace=False))
    return np.sort(np.concatenate(chosen))


def encode(labels: np.ndarray, mapping: dict[str, str]) -> tuple[np.ndarray, list[str]]:
    classes = sorted(set(mapping.values()))
    index = {c: i for i, c in enumerate(classes)}
    return pd.Series(labels).map({k: index[v] for k, v in mapping.items()}).to_numpy(np.int64), classes


def class_weights(y: np.ndarray, mode: str) -> np.ndarray | None:
    """balanced: n / (k * count). sqrt_balanced: its square root, a milder correction."""
    if mode == "none":
        return None
    counts = np.bincount(y)
    weights = len(y) / (len(counts) * np.maximum(counts, 1))
    if mode == "sqrt_balanced":
        weights = np.sqrt(weights)
    return (weights / np.average(weights, weights=counts))[y]


def block_folds(labels: np.ndarray, source_rows: np.ndarray, chunk: int, folds: int, seed: int):
    """Cross-validation folds that keep rows recorded next to each other together."""
    from sklearn.model_selection import StratifiedGroupKFold

    codes = np.unique(labels, return_inverse=True)[1]
    # Small labels need smaller blocks, as in the Phase 1 split, or they would fall into one fold.
    groups = np.empty(len(labels), np.int64)
    offset = 0
    for code in range(codes.max() + 1):
        positions = np.flatnonzero(codes == code)
        rank = np.argsort(np.argsort(source_rows[positions]))
        size = max(1, min(chunk, len(positions) // (4 * folds)))
        groups[positions] = rank // size + offset
        offset += len(positions)
    splitter = StratifiedGroupKFold(folds, shuffle=True, random_state=seed)
    return list(splitter.split(np.zeros(len(labels)), codes, groups))
