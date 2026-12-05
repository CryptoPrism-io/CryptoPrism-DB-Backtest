import pandas as pd
import pytest

from prism.grade import PART_NAMES
from trend.reads import graded_for_trend

DAY = pd.Timestamp("2024-06-01")


@pytest.fixture
def panel_rows():
    slugs = ["bitcoin", "newcoin", "tether", "thincoin", "ghost"]
    panel = pd.DataFrame({"slug": slugs, "date": DAY})
    for p in PART_NAMES:
        panel[p] = 50.0
    panel["excluded"] = [False, False, True, False, False]
    panel["too_thin"] = [False, False, False, True, False]
    panel["too_new"] = False
    return panel


@pytest.fixture
def ohlcv_rows():
    first = {"bitcoin": 120, "newcoin": 45, "tether": 120, "thincoin": 120}
    return pd.DataFrame(
        [{"slug": s, "date": DAY - pd.Timedelta(days=d), "close": 1.0} for s, d in first.items()]
    )


def test_needs_prism_graded_and_90_days(panel_rows, ohlcv_rows):
    g = graded_for_trend(panel_rows, ohlcv_rows)
    assert g.index.equals(panel_rows.index)
    assert g[panel_rows.slug == "bitcoin"].all()
    assert not g[panel_rows.slug == "newcoin"].any()
    assert not g[panel_rows.slug == "tether"].any()
    assert not g[panel_rows.slug == "thincoin"].any()
    assert not g[panel_rows.slug == "ghost"].any()


def test_exactly_90_days_counts(panel_rows, ohlcv_rows):
    ohlcv_rows.loc[ohlcv_rows.slug == "newcoin", "date"] = DAY - pd.Timedelta(days=90)
    g = graded_for_trend(panel_rows, ohlcv_rows)
    assert g[panel_rows.slug == "newcoin"].all()
