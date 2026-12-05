import numpy as np
import pandas as pd

from portfolio.run import is_leak, leak_shares, weight_days

T0 = pd.Timestamp("2024-01-01")
T1 = T0 + pd.Timedelta(days=7)


def test_weight_days_uses_days_held_until_next_rebalance_and_last_day():
    sch = {T0: pd.Series({"a": 0.5, "b": 0.5}), T1: pd.Series({"a": 1.0})}
    wd = weight_days(sch, T1 + pd.Timedelta(days=3))
    assert np.isclose(wd["a"], 0.5 * 7 + 1.0 * 3)
    assert np.isclose(wd["b"], 0.5 * 7)


def test_leak_shares_counts_stock_and_preipo_slugs():
    sch = {T0: pd.Series({"comtech-gold": 0.25, "x-pre-ipo": 0.25, "wfi": 0.25, "bitcoin": 0.25})}
    out = leak_shares(sch, T1)
    assert np.isclose(out["known_leaks_share"], 0.5)
    assert np.isclose(out["suspect_calm_share"], 0.25)
    assert out["suspect_calm_per_coin"]["kiichain"] == 0.0
    assert is_leak("apple-stock") and not is_leak("bitcoin")
