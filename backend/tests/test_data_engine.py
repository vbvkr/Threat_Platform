"""Unit tests of fingerprints, preprocessing and splits on labelled TEST FIXTURE data."""

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pydantic import ValidationError

from app.core.errors import AppError
from app.data.cic import duplicate_masks, valid_range
from app.data.fingerprint import fingerprint
from app.data.preprocessing import FittedPreprocessor, PreprocessingConfig
from app.data.profiling import profile_source
from app.data.reader import open_source
from app.data.splitting import SPLITS, allocate_rows, build_split, verify_split


def fixture_source(folder, rows=6000):
    rng = np.random.default_rng(1)
    labels = np.repeat(["Benign", "Flood", "Scan", "Rare"], [rows - 1005, 800, 200, 5])
    frame = pd.DataFrame(
        {
            "a": rng.normal(size=rows), "b": rng.integers(0, 10**6, rows).astype(float),
            "constant": 1.0, "Label": labels,
        }
    )
    frame["copy_of_a"] = frame["a"]
    frame.loc[10, "b"] = np.inf
    frame.loc[11, "b"] = -5.0
    frame.loc[20, ["a", "b", "copy_of_a"]] = frame.loc[21, ["a", "b", "copy_of_a"]].to_numpy()  # repeated
    conflicting = frame.loc[rows - 1, ["a", "b", "copy_of_a"]].to_numpy()
    frame.loc[30, ["a", "b", "copy_of_a"]] = conflicting  # same features, different label
    path = folder / "fixture.parquet"
    frame.to_parquet(path, index=False)
    return open_source(path, "parquet")


CONFIG = PreprocessingConfig(valid_ranges={"b": (0, None)}, target_rows=2000, chunk_rows=50, seed=7)


def test_fingerprint_is_order_and_null_sensitive():
    a, b = pa.array([1, 2, None]), pa.array([2.0, 1.0, 0.0])
    assert len(set(fingerprint([a, b]).tolist())) == 3
    assert not np.array_equal(fingerprint([a, b]), fingerprint([b, a]))
    assert fingerprint([pa.array([0.0])])[0] == fingerprint([pa.array([-0.0])])[0]
    assert fingerprint([pa.array([None], pa.float64())])[0] != fingerprint([pa.array([0.0])])[0]


def test_duplicates_and_conflicts_are_told_apart():
    conflicting, repeated = duplicate_masks(np.array([5, 7, 5, 7, 9], np.uint64), np.array([0, 1, 0, 2, 0]))
    assert conflicting.tolist() == [False, True, False, True, False]
    assert repeated.tolist() == [False, False, True, False, False]


def test_streamed_statistics_match_pandas(tmp_path):
    source = fixture_source(tmp_path, 100_000)  # More than one batch.
    frame = pq.read_table(source.path).to_pandas()
    entry = next(c for c in profile_source(source)["columns"] if c["name"] == "a")
    assert entry["mean"] == pytest.approx(frame["a"].mean())
    assert entry["std"] == pytest.approx(frame["a"].std())


def test_rare_labels_are_kept_whole():
    result = allocate_rows({"Benign": 9000, "Flood": 900, "Rare": 5}, 1000, "Benign", 0.5)
    assert result == {"Benign": 500, "Flood": 495, "Rare": 5}
    assert allocate_rows({"Benign": 10, "Flood": 5}, None, "Benign", 0.5) == {"Benign": 10, "Flood": 5}


def test_split_is_reproducible_separated_and_complete(tmp_path):
    source = fixture_source(tmp_path)
    _, first = build_split(source, CONFIG, tmp_path / "one", "hash")
    _, second = build_split(source, CONFIG, tmp_path / "two", "hash")
    _, other = build_split(source, CONFIG.model_copy(update={"seed": 8}), tmp_path / "three", "hash")
    assert first["content_sha256"] == second["content_sha256"] != other["content_sha256"]
    assert verify_split(tmp_path / "one")["valid"]
    assert first["labels_missing_from_a_split"] == []
    assert sum(first["rows"].values()) == pytest.approx(2000, abs=5)
    assert first["removed_rows"] == {"conflicting_labels": 2, "repeated": 1}


def test_verification_detects_tampering(tmp_path):
    build_split(fixture_source(tmp_path), CONFIG, tmp_path / "s", "hash")
    table = pq.read_table(tmp_path / "s" / "test.parquet")
    pq.write_table(table.slice(1), tmp_path / "s" / "test.parquet")
    assert verify_split(tmp_path / "s")["checks"]["data_files_match_manifest"] is False


def test_preprocessing_is_fitted_on_training_rows_only(tmp_path):
    fitted, summary = build_split(fixture_source(tmp_path), CONFIG, tmp_path / "s", "hash")
    frames = {s: pq.read_table(tmp_path / "s" / f"{s}.parquet").to_pandas() for s in SPLITS}
    assert fitted.medians["b"] == frames["train"]["b"].median()
    assert fitted.medians["b"] != pd.concat(frames.values())["b"].median()
    assert summary["features"] == ["a", "b"]
    assert summary["dropped_features"] == {"constant": "constant in training data", "copy_of_a": "identical to a"}
    assert "Label" not in fitted.features
    transformed = fitted.transform(frames["train"])
    assert transformed.mean().abs().max() < 1e-4 and not transformed.isna().any().any()
    assert FittedPreprocessor.model_validate_json((tmp_path / "s" / "preprocessor.json").read_text()) == fitted


def test_transform_cleans_values_but_never_invents_columns(tmp_path):
    fitted, _ = build_split(fixture_source(tmp_path), CONFIG, tmp_path / "s", "hash")
    result = fitted.transform(pd.DataFrame({"b": [np.inf, -1.0], "a": [np.nan, 0.0]}))
    expected = (fitted.medians["b"] - fitted.means["b"]) / fitted.stds["b"]
    assert list(result.columns) == ["a", "b"]
    assert result["b"].tolist() == pytest.approx([expected, expected], rel=1e-5)
    with pytest.raises(AppError) as error:
        fitted.transform(pd.DataFrame({"a": [1.0]}))
    assert error.value.details == {"missing": ["b"]}


def test_invalid_configuration_is_rejected():
    with pytest.raises(ValidationError):
        PreprocessingConfig(ratios={"train": 0.9, "validation": 0.2, "test": 0.1})
    with pytest.raises(ValidationError):
        PreprocessingConfig(unknown_option=1)


def test_cic_value_ranges():
    assert valid_range("Init Fwd Win Bytes") == (-1.0, 65_535.0)
    assert valid_range("Flow IAT Max") == (0.0, 120_000_000.0)
    assert valid_range("Fwd Header Length") == (0.0, None)
