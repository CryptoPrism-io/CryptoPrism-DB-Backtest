"""Point-in-time window features per (slug, date) for the rebuilt Trend, Trend quality and
Risk-adjusted return reads.

A value for day t reads rows dated <= t only. Window features use calendar days: the w-day
window ending on t holds the rows dated t-w+1 .. t. A window needs MIN_ROWS rows, else every
window feature for that row is NaN. Rows with close <= 0 are dropped and a duplicate date keeps
the later input row, as in `prism.features`. A daily log return is log(close_t / close_prev)
only when the previous kept row is exactly 1 day earlier; otherwise NaN. NaN stays NaN: no
neutral fill, and a ratio whose denominator is zero, negative where it must be positive, or
missing is NaN.

Ratios (`window_ratios`) follow the audit, docs/specs/2026-12-04-dmv-audit.md section 3.3
(Valuation), with risk-free = 0 and r the coin's daily log returns in the window, rb Bitcoin's:
  sharpe       = mean r / std r                                   (audit: mean r / std r)
  sortino      = mean r / downdev, downdev = std(min(r, 0))       (audit: mean r / downside std)
  common_sense = mean r / |dip|, dip computed oldest-first        (audit: mean r / |maxDD|; the
                 live newest-first drawdown order is the bug the audit names, fixed here)
  treynor      = mean r / beta, beta = cov(r, rb) / var(rb) on days with both returns;
                 NaN when beta <= 0                               (audit: mean r / beta)
  information  = mean(r - rb) / std(r - rb) on days with both     (audit: mean(r-r_btc)/TE);
                 NaN for Bitcoin, whose tracking error is 0
  winloss      = up days / down days, NaN with no down day        (audit: up days / down days)
Bitcoin gets every ratio it can have (the audit's BTC-has-no-row bug is not repeated).

`resid_w` is the coin's mean daily return not explained by Bitcoin: mean r - beta * mean rb
(the OLS intercept), on days with both returns. An OLS residual with an intercept averages to
exactly 0, so the intercept is the meaningful "mean residual". NaN for bitcoin.

Classic indicators (`adx_14`, `macd_hist`, `rsi_14`, `aroon_osc_25`, `supertrend_dir`) step over
rows, not calendar days, and are NaN only during their own warm-up. Wilder smoothing is the
recursive form ewm(alpha=1/n, adjust=False) with n non-missing rows required.
"""
import warnings

import numpy as np
import pandas as pd

WINDOWS = {"s": 14, "l": 90}
MIN_ROWS = {"s": 10, "l": 60}
WINDOW_STEMS = [
    "ret", "slope", "up_share", "dip", "vol", "downdev", "sortino", "sharpe", "treynor",
    "common_sense", "information", "winloss", "resid",
]
CLASSIC_COLS = ["adx_14", "macd_hist", "rsi_14", "aroon_osc_25", "supertrend_dir"]
OUT_COLS = [f"{stem}_{k}" for k in WINDOWS for stem in WINDOW_STEMS] + CLASSIC_COLS
BENCHMARK = "bitcoin"
DAY = np.timedelta64(1, "D")


def _ratio(num, den):
    """num / den where den > 0 and finite, else NaN."""
    den = np.asarray(den, dtype=float)
    ok = np.isfinite(den) & (den > 0)
    return np.where(ok, num / np.where(ok, den, 1.0), np.nan)


def _clean(g: pd.DataFrame) -> pd.DataFrame:
    return g.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)


def _daily_returns(dates: np.ndarray, close: np.ndarray) -> np.ndarray:
    r = np.full(close.size, np.nan)
    if close.size > 1:
        step = np.diff(dates) == DAY
        r[1:] = np.where(step, np.diff(np.log(close)), np.nan)
    return r


def _window_rows(dates: np.ndarray, w: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Index matrix (n, w) of the rows in each row's w-day window, padded with the row itself,
    plus the in-window mask and the window's row count."""
    n = dates.size
    start = np.searchsorted(dates, dates - (w - 1) * DAY, side="left")
    pos = np.arange(n)
    idx = start[:, None] + np.arange(w)[None, :]
    inside = idx <= pos[:, None]
    return np.where(inside, idx, pos[:, None]), inside, pos - start + 1


def _masked(values: np.ndarray, idx: np.ndarray, inside: np.ndarray) -> np.ndarray:
    return np.where(inside, values[idx], np.nan)


def _window_block(dates, close, r, rb, w, min_rows, is_benchmark) -> dict:
    idx, inside, count = _window_rows(dates, w)
    x = _masked((dates - dates[0]) / DAY, idx, inside)
    y = _masked(np.log(close), idx, inside)
    R = _masked(r, idx, inside)
    RB = _masked(rb, idx, inside)

    out = {}
    out["ret"] = close / close[idx[:, 0]] - 1.0
    xc = x - np.nanmean(x, axis=1, keepdims=True)
    yc = y - np.nanmean(y, axis=1, keepdims=True)
    out["slope"] = _ratio(np.nansum(xc * yc, axis=1), np.nansum(xc * xc, axis=1))

    # Padding repeats the row's own close, which cannot change the running peak or the dip.
    path = close[idx]
    out["dip"] = np.min(path / np.maximum.accumulate(path, axis=1), axis=1) - 1.0

    n_ret = np.sum(np.isfinite(R), axis=1)
    up = np.sum(R > 0, axis=1)
    down = np.sum(R < 0, axis=1)
    out["up_share"] = _ratio(up, n_ret)
    out["winloss"] = _ratio(up, down)
    mean_r = np.nanmean(R, axis=1)
    out["vol"] = np.nanstd(R, axis=1, ddof=1)
    out["downdev"] = np.nanstd(np.minimum(R, 0.0), axis=1, ddof=1)
    out["sharpe"] = _ratio(mean_r, out["vol"])
    out["sortino"] = _ratio(mean_r, out["downdev"])
    out["common_sense"] = _ratio(mean_r, -out["dip"])

    both = np.isfinite(R) & np.isfinite(RB)
    Rp, RBp = np.where(both, R, np.nan), np.where(both, RB, np.nan)
    mean_rp, mean_rbp = np.nanmean(Rp, axis=1), np.nanmean(RBp, axis=1)
    cov = np.nanmean((Rp - mean_rp[:, None]) * (RBp - mean_rbp[:, None]), axis=1)
    beta = _ratio(cov, np.nanmean((RBp - mean_rbp[:, None]) ** 2, axis=1))
    beta = np.where(np.sum(both, axis=1) >= 2, beta, np.nan)
    if is_benchmark:
        beta = np.where(np.isfinite(beta), 1.0, np.nan)
    out["treynor"] = _ratio(mean_r, beta)
    diff = Rp - RBp
    out["information"] = _ratio(np.nanmean(diff, axis=1), np.nanstd(diff, axis=1, ddof=1))
    out["resid"] = np.full(close.size, np.nan) if is_benchmark else mean_rp - beta * mean_rbp

    short = count < min_rows
    return {k: np.where(short, np.nan, v) for k, v in out.items()}


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def _adx(high: pd.Series, low: pd.Series, close: pd.Series, n: int = 14) -> pd.Series:
    prev_close = close.shift()
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    up, down = high.diff(), -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0).where(up.notna())
    minus_dm = down.where((down > up) & (down > 0), 0.0).where(down.notna())
    atr = _wilder(tr, n)
    plus_di = 100 * _wilder(plus_dm, n) / atr
    minus_di = 100 * _wilder(minus_dm, n) / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    return _wilder(dx.replace([np.inf, -np.inf], np.nan), n)


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = _wilder(delta.clip(lower=0), n)
    loss = _wilder(-delta.clip(upper=0), n)
    return pd.Series(100 * _ratio(gain, gain + loss), index=close.index)


def _macd_hist(close: pd.Series) -> pd.Series:
    fast = close.ewm(span=12, adjust=False, min_periods=12).mean()
    slow = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd = fast - slow
    signal = macd.ewm(span=9, adjust=False, min_periods=9).mean()
    return (macd - signal) / close


def _aroon_osc(high: np.ndarray, low: np.ndarray, n: int = 25) -> np.ndarray:
    out = np.full(high.size, np.nan)
    if high.size <= n:
        return out
    hw = np.lib.stride_tricks.sliding_window_view(high, n + 1)[:, ::-1]
    lw = np.lib.stride_tricks.sliding_window_view(low, n + 1)[:, ::-1]
    # Reversed windows: argmax is the number of rows since the most recent extreme.
    since_high = np.argmax(np.where(np.isnan(hw), -np.inf, hw), axis=1)
    since_low = np.argmin(np.where(np.isnan(lw), np.inf, lw), axis=1)
    osc = 100.0 * (since_low - since_high) / n
    bad = np.isnan(hw).any(axis=1) | np.isnan(lw).any(axis=1)
    out[n:] = np.where(bad, np.nan, osc)
    return out


def _supertrend_dir(high: pd.Series, low: pd.Series, close: pd.Series,
                    n: int = 10, mult: float = 3.0) -> np.ndarray:
    prev_close = close.shift()
    tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
    atr = _wilder(tr, n).to_numpy()
    hl2 = ((high + low) / 2).to_numpy()
    upper_b, lower_b = (hl2 + mult * atr).tolist(), (hl2 - mult * atr).tolist()
    c = close.tolist()
    out = [np.nan] * len(c)
    upper = lower = direction = None
    # The band recursion is path-dependent, so this one indicator steps row by row.
    for i in range(len(c)):
        ub, lb = upper_b[i], lower_b[i]
        if ub != ub or lb != lb:
            upper = lower = direction = None
            continue
        if direction is None:
            upper, lower, direction = ub, lb, 1.0
        else:
            upper = ub if (ub < upper or c[i - 1] > upper) else upper
            lower = lb if (lb > lower or c[i - 1] < lower) else lower
            if direction < 0 and c[i] > upper:
                direction = 1.0
            elif direction > 0 and c[i] < lower:
                direction = -1.0
        out[i] = direction
    return np.asarray(out, dtype=float)


def _one_slug(g: pd.DataFrame, btc_ret: pd.Series, is_benchmark: bool) -> pd.DataFrame:
    dates = g["date"].to_numpy(dtype="datetime64[ns]")
    close = g["close"].to_numpy(dtype=float)
    r = _daily_returns(dates, close)
    rb = btc_ret.reindex(g["date"]).to_numpy(dtype=float)
    out = pd.DataFrame({"date": g["date"].to_numpy()})
    for k, w in WINDOWS.items():
        for stem, v in _window_block(dates, close, r, rb, w, MIN_ROWS[k], is_benchmark).items():
            out[f"{stem}_{k}"] = v
    high, low, c = g["high"].astype(float), g["low"].astype(float), g["close"].astype(float)
    out["adx_14"] = _adx(high, low, c).to_numpy()
    out["macd_hist"] = _macd_hist(c).to_numpy()
    out["rsi_14"] = _rsi(c).to_numpy()
    out["aroon_osc_25"] = _aroon_osc(high.to_numpy(), low.to_numpy())
    out["supertrend_dir"] = _supertrend_dir(high, low, c)
    return out


def window_features(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """Window and classic features keyed (slug, date); see the module docstring."""
    df = ohlcv.loc[ohlcv["close"] > 0, ["slug", "date", "high", "low", "close"]].copy()
    df["date"] = pd.to_datetime(df["date"])
    btc = _clean(df[df["slug"] == BENCHMARK])
    btc_ret = pd.Series(_daily_returns(btc["date"].to_numpy(dtype="datetime64[ns]"),
                                       btc["close"].to_numpy(dtype=float)), index=btc["date"])
    pieces = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN windows give NaN, as intended
        for slug, g in df.groupby("slug", sort=True):
            part = _one_slug(_clean(g), btc_ret, slug == BENCHMARK)
            part.insert(0, "slug", slug)
            pieces.append(part)
    if not pieces:
        return pd.DataFrame(columns=["slug", "date", *OUT_COLS])
    res = pd.concat(pieces, ignore_index=True)
    res[OUT_COLS] = res[OUT_COLS].replace([np.inf, -np.inf], np.nan)
    return res[["slug", "date", *OUT_COLS]]
