"""Summary statistics for numeric columns."""

from __future__ import annotations

import pandas as pd


def numeric_summary(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Mean, min and max of each numeric column; other columns are left out."""
    numeric = frame.select_dtypes("number")
    return {
        str(column_name): {
            "mean": float(numeric[column_name].mean()),
            "min": float(numeric[column_name].min()),
            "max": float(numeric[column_name].max()),
        }
        for column_name in numeric.columns
    }
