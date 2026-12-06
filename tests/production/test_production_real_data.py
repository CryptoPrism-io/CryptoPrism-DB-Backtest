"""Checks on the sealed local data (skipped when data/ is absent)."""
import hashlib
from dataclasses import fields
from pathlib import Path

import pandas as pd
import pytest

PANEL = Path("data/portfolio/panel_fixed_0.5.parquet")
pytestmark = pytest.mark.skipif(not PANEL.exists(), reason="sealed data not present")

# load() before inputs_from_ohlcv existed (commit 8fdcdf2): shape, content hash, column hash per field.
LOAD_BEFORE = {
    "open": ((4600, 666), "47f9695dd0b53c6b", "465be5154bc4"),
    "high": ((4600, 666), "6a79850e73c71367", "465be5154bc4"),
    "low": ((4600, 666), "f60f982b9e74db48", "465be5154bc4"),
    "close": ((4600, 666), "3136f093657975d4", "465be5154bc4"),
    "volume": ((4600, 666), "562c6155800cd502", "465be5154bc4"),
    "open_c": ((4600, 666), "7bf28982912526de", "465be5154bc4"),
    "high_c": ((4600, 666), "5efceda44dbee29e", "465be5154bc4"),
    "low_c": ((4600, 666), "e709f637367eaa24", "465be5154bc4"),
    "close_c": ((4600, 666), "0849bede14354ffc", "465be5154bc4"),
    "raw_jump": ((4600, 666), "c1084f73f55f708a", "465be5154bc4"),
    "grades": ((1986050, 3), "5bf220b201f20419", "0db9e1c97bb7"),
    "universe": ((4600, 666), "badc4379d483e508", "465be5154bc4"),
    "shortable": ((4600, 666), "3abac4cc71eb9012", "465be5154bc4"),
}


def _fingerprint(name, v):
    frame = v if name == "grades" else v.reset_index()
    h = hashlib.sha256(pd.util.hash_pandas_object(frame, index=False).values.tobytes()).hexdigest()[:16]
    hc = hashlib.sha256("|".join(map(str, v.columns)).encode()).hexdigest()[:12]
    return v.shape, h, hc


@pytest.fixture(scope="module")
def sealed():
    from signals.data import load
    return load()


def test_production_load_outputs_unchanged(sealed):
    for f in fields(sealed):
        assert _fingerprint(f.name, getattr(sealed, f.name)) == LOAD_BEFORE[f.name], f.name


def test_production_load_equals_inputs_from_ohlcv(sealed):
    from portfolio.data import daily_grades
    from prism.research import load_ohlcv
    from signals.data import SEAL_DATE, inputs_from_ohlcv

    direct = inputs_from_ohlcv(load_ohlcv(), daily_grades(pd.read_parquet(PANEL)), until=SEAL_DATE)
    for f in fields(sealed):
        a, b = getattr(sealed, f.name), getattr(direct, f.name)
        if f.name == "grades":
            pd.testing.assert_frame_equal(a, b)
        else:
            pd.testing.assert_frame_equal(a, b, check_freq=False)


def test_production_grades_match_research():
    """OHLCV-only grades (production) equal daily_grades(panel_fixed_0.5) on 30+ dates in 2025: the graded
    set, the grade values, and so the top-100 universe and the floor-50 gate."""
    from portfolio.data import daily_grades
    from prism.research import load_ohlcv
    from production.daily import HISTORY_DAYS, first_seen, prism_ranks
    from signals.data import universe, wide

    ohlcv = load_ohlcv()
    ohlcv = ohlcv[ohlcv["date"] <= "2025-11-30"]
    live_start = pd.Timestamp("2025-09-01")
    frame = ohlcv[ohlcv["date"] >= live_start - pd.Timedelta(days=HISTORY_DAYS)]
    prod = daily_grades(prism_ranks(frame, first_seen(ohlcv)))
    research = daily_grades(pd.read_parquet(PANEL))

    dates = pd.date_range("2025-01-05", "2025-11-30", freq="7D")
    assert len(dates) >= 30
    a = prod[prod["date"].isin(dates)].set_index(["date", "slug"])["grade"].sort_index()
    b = research[research["date"].isin(dates)].set_index(["date", "slug"])["grade"].sort_index()
    assert a.index.equals(b.index), "graded sets differ"
    assert (a - b).abs().max() < 1e-9

    close, volume = wide(frame, "close"), wide(frame, "volume")
    ua = universe(close, volume, prod).loc[dates]
    ub = universe(close, volume, research[research["date"] >= frame["date"].min()]).loc[dates]
    pd.testing.assert_frame_equal(ua, ub)
    # 2 Mar and 4 May 2025 have no grades in either (the known grade gaps); every other date is full
    assert (ua.sum(axis=1) == 100).sum() >= 30
    gate = lambda g: (g >= 50.0) & ua.stack().reindex(g.index, fill_value=False)
    pd.testing.assert_series_equal(gate(a), gate(b))
