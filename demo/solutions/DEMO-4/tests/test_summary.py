import pandas as pd

from app.summary import numeric_summary


def test_summarises_numeric_columns():
    frame = pd.DataFrame({"price": [1.0, 2.0, 6.0]})
    assert numeric_summary(frame) == {"price": {"mean": 3.0, "min": 1.0, "max": 6.0}}


def test_text_columns_are_left_out():
    frame = pd.DataFrame({"price": [1.0], "name": ["a"]})
    assert list(numeric_summary(frame)) == ["price"]


def test_single_row_works():
    frame = pd.DataFrame({"count": [4]})
    assert numeric_summary(frame) == {"count": {"mean": 4.0, "min": 4.0, "max": 4.0}}
