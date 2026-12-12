"""The benchmark judge. Written before any run; never copied into an agent's workspace.

Every condition (A, B, C) is scored by how many of these pass on its final code. They check only
what the tickets in demo/tickets.yaml promise, so a correct solution passes all of them.
"""

import pandas as pd
import pytest

from app.profiling import count_missing
from app.summary import numeric_summary


def test_count_missing_counts_each_column():
    frame = pd.DataFrame({"price": [1.0, None, 3.0], "name": ["a", None, None]})
    assert count_missing(frame) == {"price": 1, "name": 2}


def test_count_missing_reports_columns_without_gaps_as_zero():
    frame = pd.DataFrame({"price": [1.0, 2.0]})
    assert count_missing(frame) == {"price": 0}


def test_count_missing_counts_an_all_missing_column():
    frame = pd.DataFrame({"empty": [None, None, None]})
    assert count_missing(frame) == {"empty": 3}


def test_count_missing_on_an_empty_frame_is_empty():
    assert count_missing(pd.DataFrame()) == {}


def test_numeric_summary_gives_mean_min_max():
    frame = pd.DataFrame({"price": [1.0, 2.0, 6.0]})
    assert numeric_summary(frame) == {"price": {"mean": 3.0, "min": 1.0, "max": 6.0}}


def test_numeric_summary_handles_integer_columns():
    summary = numeric_summary(pd.DataFrame({"count": [1, 2]}))
    assert summary["count"]["mean"] == pytest.approx(1.5)
    assert (summary["count"]["min"], summary["count"]["max"]) == (1.0, 2.0)


def test_numeric_summary_leaves_out_text_columns():
    frame = pd.DataFrame({"price": [1.0, 3.0], "name": ["a", "b"]})
    assert list(numeric_summary(frame)) == ["price"]


def test_numeric_summary_works_on_a_single_row():
    assert numeric_summary(pd.DataFrame({"x": [4]})) == {"x": {"mean": 4.0, "min": 4.0, "max": 4.0}}


def test_numeric_summary_on_an_empty_frame_is_empty():
    assert numeric_summary(pd.DataFrame()) == {}
