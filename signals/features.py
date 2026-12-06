"""Point-in-time features: every value on day t uses raw prices dated <= t only.

Features read the RAW tables (Ruling P1): cleaned prices look at t+1..t+7.
Windows count rows of the calendar-day index; a window with fewer than 80% of its days present is NaN.
"""
import math

import numpy as np
import pandas as pd

BTC = "bitcoin"
COVERAGE = 0.8


def _minp(n: int) -> int:
    return math.ceil(COVERAGE * n)


def _mean(x, n):
    return x.rolling(n, min_periods=_minp(n)).mean()


def _wilder(x: pd.DataFrame, n: int) -> pd.DataFrame:
    """Wilder smoothing: seed with the mean of the first n consecutive values, then
    s_t = (s_{t-1} * (n - 1) + x_t) / n. A missing x_t keeps the state and gives NaN that day."""
    seed = x.rolling(n, min_periods=n).mean().to_numpy()
    vals = x.to_numpy(dtype=float)
    out = np.full(vals.shape, np.nan)
    state = np.full(vals.shape[1], np.nan)
    for i in range(len(vals)):
        v = vals[i]
        nxt = (state * (n - 1) + v) / n
        state = np.where(np.isnan(state), seed[i], np.where(np.isnan(v), state, nxt))
        out[i] = np.where(np.isnan(v), np.nan, state)
    return pd.DataFrame(out, index=x.index, columns=x.columns)


def _atr(high, low, close, n=14):
    prev = close.shift(1)
    hl = high - low
    tr = np.fmax(hl, np.fmax((high - prev).abs(), (low - prev).abs()))
    return _wilder(tr.where(hl.notna()), n)


def _rsi(close, n=14):
    d = close.diff()
    gain = _wilder(d.clip(lower=0), n)
    loss = _wilder((-d).clip(lower=0), n)
    rs = gain / loss
    return (100 - 100 / (1 + rs)).where(loss > 0, 100.0).where(gain.notna() & loss.notna())


def btc_regime_inputs(close: pd.DataFrame) -> pd.DataFrame:
    c = close[BTC]
    vol30 = np.log(c / c.shift(1)).rolling(30, min_periods=_minp(30)).std()
    return pd.DataFrame({
        "btc_close": c,
        "btc_ma200": _mean(c, 200),
        "btc_vol30": vol30,
        "btc_vol30_p80": vol30.rolling(365, min_periods=_minp(365)).quantile(0.8),
    })


def breadth50(close: pd.DataFrame, ma50: pd.DataFrame, universe: pd.DataFrame) -> pd.Series:
    members = universe.reindex(index=close.index, columns=close.columns).fillna(False).astype(bool)
    valid = members & ma50.notna() & close.notna()
    above = (close > ma50) & valid
    return (above.sum(axis=1) / valid.sum(axis=1).replace(0, np.nan)).rename("breadth50")


def features(inp) -> dict:
    """Per-coin features on data dated <= t.

    vol_ratio is the 5-day vs 50-day ratio of close × volume. Volume is already in USD, so this also rises with
    price. It is kept as tested; changing it to plain volume would change the rule and needs new research.
    """
    close, high, low, volume = inp.close, inp.high, inp.low, inp.volume
    f = {"atr14": _atr(high, low, close)}
    for n in (20, 50, 200):
        f[f"ma{n}"] = _mean(close, n)
    for n in (5, 10, 21, 63, 126):
        f[f"ret{n}"] = close / close.shift(n) - 1
    prior = close.shift(1)
    for n in (20, 55):
        f[f"hi{n}"] = prior.rolling(n, min_periods=_minp(n)).max()
        f[f"lo{n}"] = prior.rolling(n, min_periods=_minp(n)).min()
    dollar = close * volume
    f["vol_ratio"] = (_mean(dollar, 5) / _mean(dollar, 50)).replace([np.inf, -np.inf], np.nan)
    for n in (63, 126):
        f[f"rs_btc{n}"] = f[f"ret{n}"].sub(f[f"ret{n}"][BTC], axis=0)
    f["dd90"] = close / close.rolling(90, min_periods=_minp(90)).max() - 1
    f["rsi14"] = _rsi(close)
    f["btc"] = btc_regime_inputs(close)
    f["breadth50"] = breadth50(close, f["ma50"], inp.universe)
    return f
