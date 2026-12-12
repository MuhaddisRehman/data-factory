import pandas as pd

from app.profiling import count_missing


def test_counts_missing_values_per_column():
    frame = pd.DataFrame({"price": [1.0, None, 3.0], "name": ["a", "b", None]})
    assert count_missing(frame) == {"price": 1, "name": 1}


def test_all_missing_column_counts_every_row():
    frame = pd.DataFrame({"empty": [None, None]})
    assert count_missing(frame) == {"empty": 2}


def test_empty_frame_has_no_columns():
    assert count_missing(pd.DataFrame()) == {}
