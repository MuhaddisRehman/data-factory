"""Distinct values per column."""

from __future__ import annotations

import pandas as pd


def count_unique(frame: pd.DataFrame) -> dict[str, int]:
    """Number of distinct non-missing values in each column."""
    # TODO: one entry per column, missing values not counted
    raise NotImplementedError
