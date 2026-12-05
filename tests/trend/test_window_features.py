import numpy as np
import pandas as pd
import pytest

from trend.features import window_features


def _frame(slug, dates, closes):
    closes = np.asarray(closes, dtype=float)
    return pd.DataFrame({
        "slug": slug, "symbol": slug[:3].upper(), "date": pd.to_datetime(dates),
        "open": closes, "high": closes * 1.02, "low": closes * 0.98, "close": closes,
        "volume": 1e6, "market_cap": closes * 1e6,
    })


def _wave(n, phase=0.0):
    i = np.arange(n)
    return 100 * np.exp(0.002 * i + 0.08 * np.sin(i / 5 + phase))


@pytest.fixture
def ohlcv_one_coin():
    dates = pd.date_range("2020-10-01", "2021-06-01", freq="D")
    return _frame("coin", dates, _wave(len(dates)))


@pytest.fixture
def two_coins_with_bitcoin():
    dates = pd.date_range("2021-01-01", periods=150, freq="D")
    return pd.concat([_frame("bitcoin", dates, _wave(150)),
                      _frame("altcoin", dates, _wave(150, phase=1.0))], ignore_index=True)


@pytest.fixture
def gappy_coin():
    # 40 rows inside the last 90 days, every other day before that
    early = pd.date_range("2021-01-01", "2021-03-31", freq="D")
    late = pd.date_range("2021-04-01", periods=39, freq="2D")  # to 2021-06-16
    dates = early.append(late).append(pd.DatetimeIndex(["2021-06-29"]))
    assert (dates >= pd.Timestamp("2021-04-01")).sum() == 40  # the 90 days ending 2021-06-29
    return _frame("gappy", dates, _wave(len(dates)))


def test_no_look_ahead(ohlcv_one_coin):
    a = window_features(ohlcv_one_coin)
    changed = ohlcv_one_coin.copy()
    for c in ("open", "high", "low", "close"):
        changed.loc[changed.date > "2021-03-01", c] *= 3
    b = window_features(changed)
    pd.testing.assert_frame_equal(a[a.date <= "2021-03-01"], b[b.date <= "2021-03-01"])
    assert not a[a.date > "2021-03-01"].equals(b[b.date > "2021-03-01"])


def test_return_and_slope_on_a_known_path():
    # 14 daily closes doubling linearly in log space from 100 to 200; the 14-day window
    # ending on the last row starts at the first row, so ret_s is exactly 1.
    dates = pd.date_range("2021-01-01", periods=14, freq="D")
    closes = 100 * np.exp(np.log(2) * np.arange(14) / 13)
    row = window_features(_frame("coin", dates, closes)).iloc[-1]
    assert row.ret_s == pytest.approx(1.0, rel=1e-3)
    assert row.slope_s == pytest.approx(np.log(2) / 13, rel=1e-3)
    assert np.isnan(row.ret_l)  # 14 rows < 60


def test_dip_and_up_share():
    # closes 100, 110, 90, 95, 120 inside the window, then a rise with two small dips
    # so the window holds the 10-row minimum: 9 up days, 3 down days.
    closes = [100, 110, 90, 95, 120, 121, 122, 118, 123, 124, 120, 125, 126]
    dates = pd.date_range("2021-01-01", periods=len(closes), freq="D")
    row = window_features(_frame("coin", dates, closes)).iloc[-1]
    assert row.dip_s == pytest.approx(90 / 110 - 1)
    assert row.up_share_s == pytest.approx(3 / 4)
    assert row.winloss_s == pytest.approx(9 / 3)


def test_bitcoin_has_no_residual_but_has_ratios(two_coins_with_bitcoin):
    out = window_features(two_coins_with_bitcoin)
    btc = out[out.slug == "bitcoin"].iloc[-1]
    alt = out[out.slug == "altcoin"].iloc[-1]
    assert np.isnan(btc.resid_l) and np.isfinite(btc.sharpe_l)
    assert np.isfinite(btc.sortino_l) and np.isfinite(btc.common_sense_l)
    assert btc.treynor_l == pytest.approx(btc.sharpe_l * btc.vol_l)  # beta of bitcoin on itself is 1
    assert np.isfinite(alt.resid_l) and np.isfinite(alt.information_l)


def test_windows_are_calendar_days_and_minimums_apply(gappy_coin):
    out = window_features(gappy_coin)
    last = out.iloc[-1]
    assert np.isnan(last.vol_l)   # 40 rows in 90 days
    assert np.isnan(last.ret_l) and np.isnan(last.sharpe_l)


def test_classic_indicators_warm_up_then_have_values(ohlcv_one_coin):
    out = window_features(ohlcv_one_coin)
    assert np.isnan(out.adx_14.iloc[0]) and np.isnan(out.macd_hist.iloc[0])
    last = out.iloc[-1]
    assert 0 <= last.adx_14 <= 100 and 0 <= last.rsi_14 <= 100
    assert -100 <= last.aroon_osc_25 <= 100
    assert last.supertrend_dir in (-1.0, 1.0) and np.isfinite(last.macd_hist)
