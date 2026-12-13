"""Vectorised 64-bit row fingerprints for duplicate and leakage analysis.

Two different rows share a fingerprint with probability about n^2 / 2^65, roughly
2e-6 for the whole 9.17 million row collection, so counts are treated as exact.
"""

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from app.data.reader import simple_type

_GOLDEN = np.uint64(0x9E3779B97F4A7C15)
_M1 = np.uint64(0xBF58476D1CE4E5B9)
_M2 = np.uint64(0x94D049BB133111EB)
_NULL = np.uint64(0x6A09E667F3BCC909)
_NAN = np.uint64(0xBB67AE8584CAA73B)


def _mix(x: np.ndarray) -> np.ndarray:
    """SplitMix64 finaliser."""
    x = (x ^ (x >> np.uint64(30))) * _M1
    x = (x ^ (x >> np.uint64(27))) * _M2
    return x ^ (x >> np.uint64(31))


def _bits(array: pa.Array) -> np.ndarray:
    nulls = array.is_null().to_numpy(zero_copy_only=False) if array.null_count else None
    kind = simple_type(array.type)
    if kind in ("integer", "float"):
        # Whole numbers hash alike whether stored as integer or float.
        values = array.cast(pa.float64(), safe=False).to_numpy(zero_copy_only=False) + 0.0
        bits = np.ascontiguousarray(values).view(np.uint64).copy()
        bits[np.isnan(values)] = _NAN
    else:
        encoded = array.cast(pa.string()).dictionary_encode()
        words = np.asarray(encoded.dictionary.to_pylist(), dtype=object)
        codes = pc.fill_null(encoded.indices, 0).to_numpy(zero_copy_only=False)
        hashed = pd.util.hash_array(words) if len(words) else np.zeros(1, np.uint64)
        bits = hashed[codes]
    if nulls is not None:
        bits[nulls] = _NULL
    return bits


def fingerprint(arrays: list[pa.Array]) -> np.ndarray:
    """One uint64 per row; column order matters."""
    result = np.zeros(len(arrays[0]), dtype=np.uint64)
    with np.errstate(over="ignore"):
        for array in arrays:
            result = _mix((result ^ _bits(array)) + _GOLDEN)
    return result
