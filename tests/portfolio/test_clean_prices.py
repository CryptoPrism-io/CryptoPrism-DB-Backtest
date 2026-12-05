import numpy as np
import pandas as pd

from portfolio.data import clean_prices
from portfolio.engine import simulate

IDX = pd.date_range("2024-01-01", periods=12)


def _frame(**cols):
    return pd.DataFrame({k: np.array(v, dtype=float) for k, v in cols.items()}, index=IDX)


def test_reverting_spike_keeps_the_last_good_close():
    close = _frame(a=[1, 1, 1, 50, 1.1, 1, 1, 1, 1, 1, 1, 1])
    clean, counts = clean_prices(close)
    assert clean["a"].iloc[3] == 1.0
    assert clean["a"].notna().all()
    assert counts.loc["a", "spikes"] == 1 and counts.loc["a", "dips"] == 0


def test_multi_day_spike_is_removed_day_by_day():
    close = _frame(a=[1, 1, 30, 32, 31, 1.2, 1, 1, 1, 1, 1, 1])
    clean, counts = clean_prices(close)
    assert (clean["a"].iloc[2:5] == 1.0).all() and clean["a"].iloc[5] == 1.2
    assert counts.loc["a", "spikes"] == 3


def test_reverting_dip_keeps_the_last_good_close():
    close = _frame(a=[2, 2, 2, 0.05, 1.9, 2, 2, 2, 2, 2, 2, 2])
    clean, counts = clean_prices(close)
    assert clean["a"].iloc[3] == 2.0
    assert counts.loc["a", "dips"] == 1 and counts.loc["a", "spikes"] == 0


def test_sustained_10x_move_is_kept():
    close = _frame(a=[1, 1, 1, 12, 13, 12, 14, 15, 13, 12, 14, 15],
                   b=[5, 5, 5, 0.3, 0.3, 0.4, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3],
                   c=[1.0] * 12)
    clean, counts = clean_prices(close)
    pd.testing.assert_frame_equal(clean, close)
    assert counts.empty


def test_spike_that_reverts_after_more_than_seven_days_is_kept():
    close = _frame(a=[1, 1, 20, 20, 20, 20, 20, 20, 20, 20, 1, 1])
    clean, _ = clean_prices(close)
    pd.testing.assert_frame_equal(clean, close)


def test_real_gaps_stay_gaps_and_spikes_compare_with_the_last_good_close():
    close = _frame(a=[1, 1, np.nan, 40, np.nan, 1, 1, 1, 1, 1, 1, 1])
    clean, counts = clean_prices(close)
    assert clean["a"].iloc[3] == 1.0 and clean["a"].isna().sum() == 2
    assert counts.loc["a", "spikes"] == 1


def test_spike_on_a_rebalance_day_keeps_the_coin_at_its_last_good_price():
    # day 3 is a rebalance day and a bad close; the coin must still be bought, at 2.0
    close = _frame(a=[2, 2, 2, 90, 2.2, 2.2, 2.2, 2.2, 2.2, 2.2, 2.2, 2.2], b=[1.0] * 12)
    clean, _ = clean_prices(close)
    sched = {IDX[0]: pd.Series({"a": 0.5, "b": 0.5}), IDX[3]: pd.Series({"a": 0.5, "b": 0.5})}
    res = simulate(sched, clean, cost=0.0)
    assert res["cash"].max() == 0.0  # no weight dropped or turned to cash
    assert res["turnover"].iloc[3] == 0.0  # weights unchanged: 'a' was held at its last good price
    assert np.isclose(res["equity"].iloc[3], 100.0)  # 0% return on the bad day
    assert np.isclose(res["equity"].iloc[4], 100.0 * (0.5 * 1.1 + 0.5))
