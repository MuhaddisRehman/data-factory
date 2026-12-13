"""Distinct values per column."""

from __future__ import annotations

import pandas as pd


def count_unique(frame: pd.DataFrame) -> dict[str, int]:
    """Number of distinct non-missing values in each column."""
    return {str(column_name): int(frame[column_name].nunique()) for column_name in frame.columns}
