
"""
THREATPLATFORM - Data Processing Pipeline

Cleans uploaded network traffic datasets before prediction.
"""

import numpy as np
import pandas as pd


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """
    Clean a network traffic DataFrame.

    Operations:
    - Remove whitespace from column names.
    - Reject duplicate columns.
    - Replace infinite values with NaN.
    - Preserve missing values for training-fitted imputation.
    """

    if not isinstance(df, pd.DataFrame):
        raise TypeError("Input must be a pandas DataFrame.")

    df = df.copy()

    df.columns = df.columns.astype(str).str.strip()

    if df.columns.duplicated().any():
        raise ValueError("Duplicate feature columns are not supported")

    df = df.replace(
        [np.inf, -np.inf],
        np.nan,
    )

    numeric_columns = df.select_dtypes(
        include=[np.number]
    ).columns

    # Missing values are imputed by the fitted training pipeline.

    return df
