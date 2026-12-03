import numpy as np
import pandas as pd
import pytest

from prism.features import price_parts


def make(closes, start="2020-01-01", slug="coin", volume=1000.0, market_cap=1e6, dates=None):
    if dates is None:
        dates = pd.date_range(start, periods=len(closes), freq="D")
    n = len(closes)
    return pd.DataFrame(
        {
            "slug": slug,
            "symbol": slug.upper(),
            "date": pd.to_datetime(dates),
            "open": closes,
            "high": closes,
            "low": closes,
            "close": np.asarray(closes, dtype=float),
            "volume": np.full(n, volume, dtype=float),
            "market_cap": np.full(n, market_cap, dtype=float),
        }
    )


@pytest.fixture
def ohlcv_one_coin():
    rng = np.random.default_rng(0)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 300)))
    return make(closes)


def test_no_look_ahead(ohlcv_one_coin):
    before = price_parts(ohlcv_one_coin)
    changed = ohlcv_one_coin.copy()
    changed.loc[changed.date > "2020-03-01", "close"] *= 10
    after = price_parts(changed)
    pd.testing.assert_frame_equal(
        before[before.date <= "2020-03-01"].reset_index(drop=True),
        after[after.date <= "2020-03-01"].reset_index(drop=True),
    )


def test_drawdown_on_known_path():
    parts = price_parts(make([100, 120, 60, 90]))
    assert parts.drawdown_30.iloc[2] == pytest.approx(-0.5)
    assert parts.drawdown_30.iloc[1] == 0.0


def test_drawdown_recovering_day():
    parts = price_parts(make([100, 120, 60, 90]))
    assert parts.drawdown_30.iloc[3] == pytest.approx(90 / 120 - 1)


def test_windows_are_calendar_days_across_a_gap():
    early = pd.date_range("2020-01-01", periods=10, freq="D")
    last = pd.to_datetime(["2020-02-19"])  # 40 days after the 10th row
    closes = [100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 5]
    parts = price_parts(make(closes, dates=list(early) + list(last)))
    assert parts.drawdown_30.iloc[-1] == 0.0
    assert parts.drawdown_90.iloc[-1] == pytest.approx(5 / 100 - 1)


def test_bad_rows_do_not_produce_inf():
    df = make([100, 101, 0, 103, 104, 105])
    df.loc[3, "volume"] = 0.0
    df.loc[4, "market_cap"] = 0.0
    parts = price_parts(df)
    assert len(parts) == 5  # the close == 0 row is dropped
    assert not np.isinf(parts.select_dtypes("number").to_numpy()).any()


def test_zero_market_cap_gives_nan_turnover():
    parts = price_parts(make([100, 101, 102], market_cap=0.0))
    assert parts.turnover_30.isna().all()


def test_minimum_history_gives_nan():
    rng = np.random.default_rng(1)
    parts = price_parts(make(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 50)))))
    last = parts.iloc[-1]
    assert np.isnan(last.vol_180) and np.isnan(last.tail_risk_180)
    assert not np.isnan(last.vol_30)


def test_vol_and_cvar_values():
    rng = np.random.default_rng(2)
    rets = rng.normal(0, 0.02, 200)
    closes = 100 * np.exp(np.cumsum(rets))
    parts = price_parts(make(closes))
    window = np.diff(np.log(closes))[-180:]
    assert parts.vol_180.iloc[-1] == pytest.approx(window.std(ddof=1))
    cutoff = np.quantile(window, 0.05)
    assert parts.tail_risk_180.iloc[-1] == pytest.approx(window[window <= cutoff].mean())
    assert parts.tail_risk_180.iloc[-1] < 0


def test_liquidity_medians():
    df = make([100.0] * 5)
    df["volume"] = [10.0, 20.0, 30.0, 40.0, 50.0]
    df["market_cap"] = 100.0
    parts = price_parts(df)
    assert parts.dollar_volume_30.iloc[-1] == 30.0
    assert parts.turnover_30.iloc[-1] == pytest.approx(0.3)


def test_slugs_are_independent_and_output_keyed():
    df = pd.concat([make([100, 50], slug="a"), make([10, 20], slug="b")])
    parts = price_parts(df)
    assert list(parts.columns[:2]) == ["slug", "date"]
    assert parts[parts.slug == "a"].drawdown_30.iloc[-1] == pytest.approx(-0.5)
    assert parts[parts.slug == "b"].drawdown_30.iloc[-1] == 0.0


def test_gap_return_excluded_from_vol():
    rng = np.random.default_rng(3)
    closes = list(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 25))))
    dates = list(pd.date_range("2020-01-01", periods=12, freq="D"))
    dates += list(pd.date_range("2020-01-14", periods=13, freq="D"))  # skips 01-13
    parts = price_parts(make(closes, dates=dates))
    r = np.diff(np.log(closes))
    keep = np.array([(dates[i + 1] - dates[i]).days == 1 for i in range(24)])
    assert parts.vol_30.iloc[-1] == pytest.approx(r[keep].std(ddof=1))


def test_dropped_zero_close_day_creates_no_return():
    closes = [100.0] * 5 + [0.0] + [100.0] * 25
    parts = price_parts(make(closes))
    r = parts.set_index("date").vol_30
    # the only non-NaN returns are 0 (flat), so vol is 0, not inflated by a 2-day step
    closes2 = [100.0] * 5 + [0.0] + [200.0] + [200.0] * 24
    p2 = price_parts(make(closes2))
    # return across the dropped day (100 -> 200) must not count
    assert p2.vol_30.iloc[-1] == pytest.approx(0.0)
    assert r.iloc[-1] == pytest.approx(0.0)
