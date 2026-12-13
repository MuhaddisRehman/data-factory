import pandas as pd

from app.uniques import count_unique


def test_counts_distinct_values_per_column():
    frame = pd.DataFrame({"city": ["Lahore", "Lahore", "Karachi"], "price": [1.0, 2.0, 2.0]})
    assert count_unique(frame) == {"city": 2, "price": 2}


def test_missing_values_are_not_counted():
    frame = pd.DataFrame({"city": ["Lahore", None, None]})
    assert count_unique(frame) == {"city": 1}


def test_empty_frame_gives_empty_result():
    assert count_unique(pd.DataFrame()) == {}
