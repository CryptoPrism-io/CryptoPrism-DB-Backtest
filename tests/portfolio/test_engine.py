import numpy as np
import pandas as pd
import pytest

from portfolio.engine import simulate

DAYS = pd.date_range("2018-01-01", periods=10, freq="D")


def frame(**cols):
    return pd.DataFrame(cols, index=DAYS, dtype=float)


def test_flat_prices_zero_cost_stays_100():
    close = frame(a=[5.0] * 10, b=[2.0] * 10)
    sched = {DAYS[0]: pd.Series({"a": 0.5, "b": 0.5}), DAYS[7]: pd.Series({"a": 1.0})}
    out = simulate(sched, close, cost=0.0)
    assert list(out.columns) == ["equity", "ret", "turnover", "cash"]
    assert out.index[0] == DAYS[0] and out.index[-1] == DAYS[-1]
    np.testing.assert_allclose(out["equity"], 100.0)
    np.testing.assert_allclose(out["ret"], 0.0)


def test_first_rebalance_cost():
    close = frame(a=[5.0] * 10, b=[2.0] * 10)
    out = simulate({DAYS[0]: pd.Series({"a": 0.5, "b": 0.5})}, close, cost=0.002)
    assert out["turnover"].iloc[0] == pytest.approx(1.0)
    assert out["equity"].iloc[0] == pytest.approx(100 * (1 - 0.002 * 1.0))
    assert out["equity"].iloc[1] == pytest.approx(100 * (1 - 0.002 * 1.0))
    assert out["equity"].iloc[-1] == pytest.approx(100 * (1 - 0.002 * 1.0))
    assert (out["turnover"].iloc[1:] == 0).all()


def test_two_coins_drift_between_rebalances():
    a = [1, 1.2, 1.4, 1.6, 1.8, 1.9, 2.0, 2.0, 2.0, 2.0]
    close = frame(a=a, b=[3.0] * 10)
    sched = {DAYS[0]: pd.Series({"a": 0.5, "b": 0.5}), DAYS[7]: pd.Series({"a": 0.5, "b": 0.5})}
    out = simulate(sched, close, cost=0.0)
    assert out["equity"].loc[DAYS[7]] == pytest.approx(150.0)
    # drifted weights at day 7 are 2/3 and 1/3, so moving back to 1/2 each costs 1/6 + 1/6
    assert out["turnover"].loc[DAYS[7]] == pytest.approx(1 / 3)
    with_cost = simulate(sched, close, cost=0.002)
    assert with_cost["equity"].loc[DAYS[7]] == pytest.approx(100 * 0.998 * 1.5 * (1 - 0.002 / 3))


def test_dead_coin_turns_to_cash():
    a = [1.0, 1.1, 1.2, 1.5] + [np.nan] * 6
    close = frame(a=a, b=[1.0] * 10)
    sched = {DAYS[0]: pd.Series({"a": 0.5, "b": 0.5}), DAYS[7]: pd.Series({"a": 0.5, "b": 0.5})}
    out = simulate(sched, close, cost=0.0)
    assert out["equity"].loc[DAYS[3]] == pytest.approx(50 * 1.5 + 50)
    np.testing.assert_allclose(out["equity"].loc[DAYS[4]:], 125.0)
    np.testing.assert_allclose(out["ret"].loc[DAYS[4]:], 0.0)
    assert out["cash"].loc[DAYS[3]] == pytest.approx(0.0)
    assert out["cash"].loc[DAYS[4]] == pytest.approx(75 / 125)
    # day 7: a has no close so all goes to b; the dead value is already cash, so turnover is 0.6, not 1.2
    assert out["turnover"].loc[DAYS[7]] == pytest.approx(0.6)
    assert out["cash"].loc[DAYS[7]] == pytest.approx(0.0)


def test_gap_is_not_death():
    a = [1.0, 1.0, np.nan, np.nan, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0]
    close = frame(a=a)
    out = simulate({DAYS[0]: pd.Series({"a": 1.0})}, close, cost=0.0)
    np.testing.assert_allclose(out["equity"].loc[DAYS[2]:DAYS[3]], 100.0)
    assert out["equity"].loc[DAYS[4]] == pytest.approx(200.0)
    np.testing.assert_allclose(out["cash"], 0.0)


def test_pick_without_price_is_reweighted():
    close = frame(a=[1.0] * 10, b=[1.0, 2.0] + [2.0] * 8, c=[np.nan] * 3 + [1.0] * 7)
    sched = {DAYS[0]: pd.Series({"a": 0.25, "b": 0.25, "c": 0.5, "zzz": 0.1})}
    out = simulate(sched, close, cost=0.0)
    assert out["turnover"].iloc[0] == pytest.approx(1.0)
    assert out["equity"].loc[DAYS[1]] == pytest.approx(150.0)


def test_returns_start_day_after_rebalance():
    a = [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 3.0, 3.0, 3.0]
    close = frame(a=a, b=[1.0] * 10)
    sched = {DAYS[0]: pd.Series({"b": 1.0}), DAYS[7]: pd.Series({"a": 1.0})}
    out = simulate(sched, close, cost=0.0)
    np.testing.assert_allclose(out["equity"], 100.0)
    assert out["turnover"].loc[DAYS[7]] == pytest.approx(2.0)


def test_empty_picks_hold_cash():
    close = frame(a=[1.0, 2.0] + [2.0] * 8)
    out = simulate({DAYS[0]: pd.Series(dtype=float)}, close, cost=0.002)
    np.testing.assert_allclose(out["equity"], 100.0)
    np.testing.assert_allclose(out["cash"], 1.0)
