"""Forward outcomes (labels) per (slug, date).

A label for day t reads rows AFTER t; they are the targets, never inputs.
Windows are calendar days over each coin's own rows with close > 0.
A label whose horizon passes `as_of` (the last date pulled) is unknown:
NaN for floats, pd.NA for the nullable-boolean columns. Never False.

Definitions (ruling R8):
- fwd_max_drawdown_90(t) = min over rows u in (t, t+90] of
  close_u / max(close over rows in [t, u]) - 1. The close at t is a possible peak.
- crash = fwd_max_drawdown_90 < -0.5.
- L = date of the last row with date <= t+180.
  death by silence: L <= t+150 and close_L < 0.2 * max(close in [L-180, L]).
  death by volume: some calendar day d in [t+30, t+180] whose trailing 30-day
  median volume (rows in (d-30, d]) is < VOLUME_FLOOR_USD with >= 20 rows.
  death_180 = either; left_list_180 = L <= t+150 and not death_180.
- fwd_vol_30 = std of daily log returns in (t, t+30] (exact 1-day steps only,
  as in features.py), at least 20 returns.
- last_row_days_180 = days from t to L (L as above); NaN when t+180 > as_of.
- fwd_return_90 = close of the last row with date <= t+90, over close_t, minus 1;
  NaN when no row exists in (t, t+90].
- death_by_silence / death_by_volume: the two causes of death_180, for reporting
  (both can be true); unknown when death_180 is.
"""
import numpy as np
import pandas as pd

VOLUME_FLOOR_USD = 10_000
OUT_COLS = [
    "fwd_max_drawdown_90", "crash", "death_180", "left_list_180",
    "fwd_vol_30", "fwd_return_90", "last_row_days_180",
    "death_by_silence", "death_by_volume",
]
_MIN_VOL_ROWS = 20
_MIN_RET_ROWS = 20


def _days(s: pd.Series) -> np.ndarray:
    return s.to_numpy("datetime64[ns]").astype("datetime64[D]").astype(np.int64)


def _forward_drawdown(sid, day, close, horizon):
    """min over rows u in (t, t+horizon] of close_u / running max since t - 1."""
    n = len(close)
    runmax = close.copy()
    dd = np.full(n, np.inf)
    for k in range(1, horizon + 1):
        if k >= n:
            break
        m = n - k
        ok = (sid[k:] == sid[:m]) & (day[k:] - day[:m] <= horizon)
        if not ok.any():
            break
        runmax[:m] = np.where(ok, np.maximum(runmax[:m], close[k:]), runmax[:m])
        dd[:m] = np.where(ok, np.minimum(dd[:m], close[k:] / runmax[:m] - 1.0), dd[:m])
    dd[np.isinf(dd)] = np.nan
    return dd


def _trailing_peak(sid, day, close, window):
    """max close over rows in [date - window, date], same slug."""
    n = len(close)
    peak = close.copy()
    for k in range(1, window + 1):
        if k >= n:
            break
        ok = (sid[k:] == sid[:-k]) & (day[k:] - day[:-k] <= window)
        if not ok.any():
            break
        peak[k:] = np.where(ok, np.maximum(peak[k:], close[:-k]), peak[k:])
    return peak


def _forward_vol(sid, day, ret, horizon):
    """std (ddof=1) of the valid returns in rows (t, t+horizon], two-pass."""
    n = len(ret)
    cnt = np.zeros(n)
    tot = np.zeros(n)
    shifts = []
    for k in range(1, horizon + 1):
        if k >= n:
            break
        m = n - k
        ok = (sid[k:] == sid[:m]) & (day[k:] - day[:m] <= horizon) & ~np.isnan(ret[k:])
        if not (((sid[k:] == sid[:m]) & (day[k:] - day[:m] <= horizon)).any()):
            break
        shifts.append((k, m, ok))
        cnt[:m] += ok
        tot[:m] += np.where(ok, ret[k:], 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = tot / cnt
        ss = np.zeros(n)
        for k, m, ok in shifts:
            ss[:m] += np.where(ok, (ret[k:] - mean[:m]) ** 2, 0.0)
        vol = np.sqrt(ss / (cnt - 1))
    vol[cnt < _MIN_RET_ROWS] = np.nan
    return vol


def _volume_death(sid, day, volume):
    """For each row t: any calendar day d in [t+30, t+180] with a low trailing median."""
    n = len(day)
    out = np.zeros(n, dtype=bool)
    bounds = np.flatnonzero(np.r_[True, sid[1:] != sid[:-1], True])
    for a, b in zip(bounds[:-1], bounds[1:]):
        d0, d1 = day[a], day[b - 1]
        grid = np.full(d1 - d0 + 30, np.nan)  # d0 .. d1+29 (windows empty after that)
        grid[day[a:b] - d0] = volume[a:b]
        med = pd.Series(grid).rolling(30, min_periods=_MIN_VOL_ROWS).median().to_numpy()
        flag = (med < VOLUME_FLOOR_USD).astype(np.int64)  # NaN compares False
        cum = np.r_[0, np.cumsum(flag)]
        lo = np.clip(day[a:b] + 30 - d0, 0, len(grid))
        hi = np.clip(day[a:b] + 180 - d0 + 1, 0, len(grid))
        out[a:b] = (cum[np.maximum(hi, lo)] - cum[lo]) > 0
    return out


def labels(ohlcv: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    df = ohlcv.loc[ohlcv["close"] > 0, ["slug", "date", "close", "volume"]]
    df = df.sort_values(["slug", "date"]).drop_duplicates(["slug", "date"], keep="last")
    df = df.reset_index(drop=True)
    if df.empty:
        return pd.DataFrame(columns=["slug", "date", *OUT_COLS])
    n = len(df)
    sid = pd.factorize(df["slug"])[0].astype(np.int64)
    day = _days(df["date"])
    close = df["close"].to_numpy(float)
    volume = df["volume"].to_numpy(float)
    asof = int(np.datetime64(pd.Timestamp(as_of), "D").astype(np.int64))

    key = sid * 10_000_000 + day  # strictly increasing; day < 1e7
    idx = np.arange(n)

    # fwd_max_drawdown_90 / crash
    dd = _forward_drawdown(sid, day, close, 90)
    dd[day + 90 > asof] = np.nan
    crash = pd.array(np.where(np.isnan(dd), False, dd < -0.5), dtype="boolean")
    crash[np.isnan(dd)] = pd.NA

    # fwd_return_90
    last90 = np.searchsorted(key, key + 90, side="right") - 1
    ret90 = close[last90] / close - 1.0
    ret90[(day + 90 > asof) | (last90 == idx)] = np.nan

    # fwd_vol_30
    ret = np.full(n, np.nan)
    step1 = np.r_[False, (sid[1:] == sid[:-1]) & (day[1:] - day[:-1] == 1)]
    ret[1:] = np.where(step1[1:], np.log(close[1:] / close[:-1]), np.nan)
    fvol = _forward_vol(sid, day, ret, 30)
    fvol[day + 30 > asof] = np.nan

    # death_180 / left_list_180
    L = np.searchsorted(key, key + 180, side="right") - 1
    left = day[L] <= day + 150
    peak = _trailing_peak(sid, day, close, 180)
    silence = left & (close[L] < 0.2 * peak[L])
    low_volume = _volume_death(sid, day, volume)
    death = silence | low_volume
    left_list = left & ~death
    unknown = day + 180 > asof
    last_days = (day[L] - day).astype(float)
    last_days[unknown] = np.nan
    death_b = pd.array(death, dtype="boolean")
    left_b = pd.array(left_list, dtype="boolean")
    death_b[unknown] = pd.NA
    left_b[unknown] = pd.NA
    silence_b = pd.array(silence, dtype="boolean")
    volume_b = pd.array(low_volume, dtype="boolean")
    silence_b[unknown] = pd.NA
    volume_b[unknown] = pd.NA

    return pd.DataFrame(
        {
            "slug": df["slug"].to_numpy(),
            "date": df["date"].to_numpy(),
            "fwd_max_drawdown_90": dd,
            "crash": crash,
            "death_180": death_b,
            "left_list_180": left_b,
            "fwd_vol_30": fvol,
            "fwd_return_90": ret90,
            "last_row_days_180": last_days,
            "death_by_silence": silence_b,
            "death_by_volume": volume_b,
        }
    )
