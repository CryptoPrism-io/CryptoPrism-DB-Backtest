from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from signals.features import features

SLUGS = ["bitcoin", "aaa", "bbb", "ccc"]


def make_inp(n=500, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2022-01-01", periods=n, freq="D")
    rets = rng.normal(0, 0.03, size=(n, len(SLUGS)))
    close = pd.DataFrame(100 * np.exp(np.cumsum(rets, axis=0)), index=idx, columns=SLUGS)
    close.iloc[100:110, 2] = np.nan
    high = close * (1 + rng.uniform(0, 0.02, size=close.shape))
    low = close * (1 - rng.uniform(0, 0.02, size=close.shape))
    open_ = close.shift(1).fillna(close)
    volume = pd.DataFrame(rng.uniform(1e5, 1e6, size=close.shape), index=idx, columns=SLUGS)
    universe = pd.DataFrame(True, index=idx, columns=SLUGS)
    grades = pd.DataFrame({"slug": ["aaa"], "date": [idx[0]], "grade": ["A"]})
    return SimpleNamespace(open=open_, high=high, low=low, close=close, volume=volume,
                           universe=universe, grades=grades)


def test_no_look_ahead():
    inp = make_inp()
    t = inp.close.index[400]
    base = features(inp)

    after = inp.close.index > t
    rng = np.random.default_rng(1)
    for name in ("open", "high", "low", "close", "volume"):
        tbl = getattr(inp, name).copy()
        tbl.loc[after] = tbl.loc[after] * rng.uniform(0.1, 10, size=tbl.loc[after].shape)
        setattr(inp, name, tbl)
    inp.universe = inp.universe.copy()
    inp.universe.loc[after, "aaa"] = False
    changed = features(inp)

    for key, frame in base.items():
        a, b = frame.loc[:t], changed[key].loc[:t]
        if isinstance(frame, pd.Series):
            pd.testing.assert_series_equal(a, b, obj=key)
        else:
            pd.testing.assert_frame_equal(a, b, obj=key)
        assert not frame.loc[:t].isna().all().all(), key
    assert not base["rsi14"].loc[t:].equals(changed["rsi14"].loc[t:])


def test_hi20_excludes_today():
    inp = make_inp(n=60)
    feat = features(inp)
    c = inp.close["aaa"]
    t = 40
    assert feat["hi20"]["aaa"].iloc[t] == c.iloc[t - 20:t].max()
    assert feat["lo20"]["aaa"].iloc[t] == c.iloc[t - 20:t].min()

    inp.close.iloc[t, 1] = c.iloc[:t].max() * 5
    feat2 = features(inp)
    assert feat2["hi20"]["aaa"].iloc[t] == feat["hi20"]["aaa"].iloc[t]
    assert feat2["hi20"]["aaa"].iloc[t + 1] == inp.close["aaa"].iloc[t]
    assert np.isnan(feat["hi20"]["aaa"].iloc[15])


def test_atr_wilder_known_values():
    n = 20
    idx = pd.date_range("2023-01-01", periods=n, freq="D")
    close = pd.Series(100.0, index=idx)
    high = close + 1.0
    low = close - 1.0
    # Day 15 gaps up: TR = max(110-108, |110-100|, |108-100|) = 10.
    close.iloc[15], high.iloc[15], low.iloc[15] = 109.0, 110.0, 108.0
    high.iloc[16], low.iloc[16], close.iloc[16] = 110.0, 108.0, 109.0

    def frame(s):
        return pd.DataFrame({"bitcoin": s, "aaa": s})

    inp = SimpleNamespace(open=frame(close), high=frame(high), low=frame(low), close=frame(close),
                          volume=frame(close * 0 + 1.0), universe=frame(close > 0),
                          grades=pd.DataFrame(columns=["slug", "date", "grade"]))
    atr = features(inp)["atr14"]["aaa"]

    # TR = 2 for days 0..14 (day 0 has no previous close, so TR = high - low).
    assert atr.iloc[:13].isna().all()
    assert atr.iloc[13] == pytest.approx(2.0)
    assert atr.iloc[14] == pytest.approx(2.0)
    expected15 = (2.0 * 13 + 10.0) / 14
    assert atr.iloc[15] == pytest.approx(expected15)
    assert atr.iloc[16] == pytest.approx((expected15 * 13 + 2.0) / 14)


def test_breadth_uses_only_that_days_universe():
    n = 80
    idx = pd.date_range("2023-01-01", periods=n, freq="D")
    up = pd.Series(np.linspace(100, 200, n), index=idx)
    down = pd.Series(np.linspace(200, 100, n), index=idx)
    close = pd.DataFrame({"bitcoin": up, "aaa": up, "bbb": down, "ccc": down})
    universe = pd.DataFrame(False, index=idx, columns=close.columns)
    d1, d2 = idx[60], idx[61]
    universe.loc[d1, ["bitcoin", "aaa", "bbb"]] = True
    universe.loc[d2, ["bbb", "ccc"]] = True
    universe.loc[d2, "aaa"] = True
    close.loc[:, "ddd"] = np.nan
    universe.loc[:, "ddd"] = True

    inp = SimpleNamespace(open=close, high=close, low=close, close=close, volume=close * 0 + 1.0,
                          universe=universe,
                          grades=pd.DataFrame(columns=["slug", "date", "grade"]))
    b = features(inp)["breadth50"]
    assert isinstance(b, pd.Series)
    assert b[d1] == pytest.approx(2 / 3)
    assert b[d2] == pytest.approx(1 / 3)
    assert np.isnan(b[idx[10]])


def test_btc_regime_inputs():
    inp = make_inp(n=700)
    btc = features(inp)["btc"]
    assert list(btc.columns) == ["btc_close", "btc_ma200", "btc_vol30", "btc_vol30_p80"]
    c = inp.close["bitcoin"]
    t = 650
    assert btc["btc_ma200"].iloc[t] == pytest.approx(c.iloc[t - 199:t + 1].mean())
    lr = np.log(c / c.shift(1))
    assert btc["btc_vol30"].iloc[t] == pytest.approx(lr.iloc[t - 29:t + 1].std())
    v = btc["btc_vol30"]
    assert btc["btc_vol30_p80"].iloc[t] == pytest.approx(v.iloc[t - 364:t + 1].quantile(0.8))


def test_returns_rs_and_ratios():
    inp = make_inp()
    feat = features(inp)
    c = inp.close
    t = 300
    assert feat["ret63"]["aaa"].iloc[t] == pytest.approx(c["aaa"].iloc[t] / c["aaa"].iloc[t - 63] - 1)
    assert feat["rs_btc63"]["aaa"].iloc[t] == pytest.approx(
        feat["ret63"]["aaa"].iloc[t] - feat["ret63"]["bitcoin"].iloc[t])
    dv = (c * inp.volume)["aaa"]
    assert feat["vol_ratio"]["aaa"].iloc[t] == pytest.approx(
        dv.iloc[t - 4:t + 1].mean() / dv.iloc[t - 49:t + 1].mean())
    assert feat["dd90"]["aaa"].iloc[t] == pytest.approx(c["aaa"].iloc[t] / c["aaa"].iloc[t - 89:t + 1].max() - 1)
    assert ((feat["rsi14"] >= 0) & (feat["rsi14"] <= 100) | feat["rsi14"].isna()).all().all()
    # The 10-day gap in bbb (rows 100..109) leaves ma20 NaN when fewer than 16 of 20 days exist.
    assert np.isnan(feat["ma20"]["bbb"].iloc[109])
    assert not np.isnan(feat["ma20"]["bbb"].iloc[125])
