"""Per-column data-quality counts."""

from __future__ import annotations

import pandas as pd


def count_missing(frame: pd.DataFrame) -> dict[str, int]:
    """Number of missing values in each column."""
    return {str(column_name): int(frame[column_name].isna().sum()) for column_name in frame.columns}
