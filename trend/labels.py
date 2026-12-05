"""Forward labels (what happened next) per (slug, date) for the rebuilt Trend research.

A label for day t reads rows AFTER t; labels are targets, never inputs. Windows are calendar
days over each coin's own rows with close > 0; a duplicate date keeps the later input row.
For h in {14, 28}, every label is NaN when t+h > as_of or its minimum is not met. NaN, never 0.

End-row rule (fwd_rel and fwd_dip): the horizon end row is the last row dated <= t+h, and it
only counts when it is dated t+h or within the final 2 days before it (t+h-2 .. t+h). A coin
whose rows stop earlier has an unknown outcome, not a short one. fwd_vol does not use it; it
has its own minimum return count instead.

- fwd_ret_h (helper, not returned): close at the end row / close_t - 1.
- fwd_rel_h = fwd_ret_h minus the median fwd_ret_h of graded coins that day. Only coins that
  are graded on that date (per `graded`) and have a known fwd_ret_h enter the median; rows
  missing from `graded` count as not graded but still get their own label. No such coin that
  day gives NaN for every row of that day.
- fwd_dip_h = min over rows in [t, t+h] of close / running peak - 1, the peak starting at
  close_t (so the value is <= 0).
- fwd_vol_h = std (ddof=1) of daily log returns for rows dated in (t, t+h]; a return needs the
  previous row exactly 1 day earlier. At least 8 returns for h=14 and 16 for h=28.
"""
import numpy as np
import pandas as pd

HORIZONS = (14, 28)
MIN_RET_ROWS = {14: 8, 28: 16}
END_TOLERANCE = 2
OUT_COLS = [f"{stem}_{h}" for h in HORIZONS for stem in ("fwd_rel", "fwd_dip", "fwd_vol")]


def _days(s: pd.Series) -> np.ndarray:
    return s.to_numpy("datetime64[ns]").astype("datetime64[D]").astype(np.int64)


def _forward_dip(sid, day, close, h):
    n = len(close)
    peak = close.copy()
    dip = np.zeros(n)
    for k in range(1, h + 1):
        if k >= n:
            break
        m = n - k
        ok = (sid[k:] == sid[:m]) & (day[k:] - day[:m] <= h)
        if not ok.any():
            break
        peak[:m] = np.where(ok, np.maximum(peak[:m], close[k:]), peak[:m])
        dip[:m] = np.where(ok, np.minimum(dip[:m], close[k:] / peak[:m] - 1.0), dip[:m])
    return dip


def _forward_vol(sid, day, ret, h, min_rows):
    n = len(ret)
    cnt = np.zeros(n)
    tot = np.zeros(n)
    shifts = []
    for k in range(1, h + 1):
        if k >= n:
            break
        m = n - k
        in_window = (sid[k:] == sid[:m]) & (day[k:] - day[:m] <= h)
        if not in_window.any():
            break
        ok = in_window & ~np.isnan(ret[k:])
        shifts.append((k, m, ok))
        cnt[:m] += ok
        tot[:m] += np.where(ok, ret[k:], 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = tot / cnt
        ss = np.zeros(n)
        for k, m, ok in shifts:
            ss[:m] += np.where(ok, (ret[k:] - mean[:m]) ** 2, 0.0)
        vol = np.sqrt(ss / (cnt - 1))
    vol[cnt < min_rows] = np.nan
    return vol


def _prepare(ohlcv: pd.DataFrame, graded: pd.DataFrame):
    df = ohlcv.loc[ohlcv["close"] > 0, ["slug", "date", "close"]]
    df = df.sort_values(["slug", "date"]).drop_duplicates(["slug", "date"], keep="last")
    df = df.reset_index(drop=True)
    sid = pd.factorize(df["slug"])[0].astype(np.int64)
    day = _days(df["date"])
    close = df["close"].to_numpy(float)
    key = sid * 10_000_000 + day  # strictly increasing; day < 1e7
    g = df[["slug", "date"]].merge(
        graded[["slug", "date", "graded"]].drop_duplicates(["slug", "date"], keep="last"),
        on=["slug", "date"], how="left")
    is_graded = g["graded"].astype("boolean").fillna(False).to_numpy(bool)
    return df, sid, day, close, key, is_graded


def _asof_day(as_of) -> int:
    return int(np.datetime64(pd.Timestamp(as_of), "D").astype(np.int64))


def _end_row(key, day, h):
    end = np.searchsorted(key, key + h, side="right") - 1
    return end, day[end] >= day + h - END_TOLERANCE


def _relative(fwd, is_graded, day):
    ref = pd.Series(np.where(is_graded, fwd, np.nan))
    return fwd - ref.groupby(day).transform("median").to_numpy()


def forward_labels(ohlcv: pd.DataFrame, graded: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    df, sid, day, close, key, is_graded = _prepare(ohlcv, graded)
    if df.empty:
        return pd.DataFrame(columns=["slug", "date", *OUT_COLS])
    n = len(df)
    asof = _asof_day(as_of)

    ret = np.full(n, np.nan)
    step1 = np.r_[False, (sid[1:] == sid[:-1]) & (day[1:] - day[:-1] == 1)]
    ret[1:] = np.where(step1[1:], np.log(close[1:] / close[:-1]), np.nan)

    out = {"slug": df["slug"].to_numpy(), "date": df["date"].to_numpy()}
    for h in HORIZONS:
        end, end_ok = _end_row(key, day, h)
        known = (day + h <= asof) & end_ok
        fwd = np.where(known, close[end] / close - 1.0, np.nan)
        out[f"fwd_rel_{h}"] = _relative(fwd, is_graded, day)

        dip = _forward_dip(sid, day, close, h)
        out[f"fwd_dip_{h}"] = np.where(known, dip, np.nan)

        vol = _forward_vol(sid, day, ret, h, MIN_RET_ROWS[h])
        out[f"fwd_vol_{h}"] = np.where(day + h <= asof, vol, np.nan)
    return pd.DataFrame(out)[["slug", "date", *OUT_COLS]]


def skip_day_labels(ohlcv: pd.DataFrame, graded: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    """Robustness labels for the skip-a-day check; not used by the verdict.

    skip_rel_h: return from the row dated exactly t+1 to the end row of t+h (same end-row rule
    as fwd_rel_h), minus the graded median that day. rel_1d: return from t to t+1, minus the
    graded median. NaN when the t+1 row is missing. Skipping day 1 separates a 2-4 week effect
    from a one-day bounce off close_t, which both the past-return feature and fwd_rel share."""
    df, sid, day, close, key, is_graded = _prepare(ohlcv, graded)
    if df.empty:
        return pd.DataFrame(columns=["slug", "date", "rel_1d", *(f"skip_rel_{h}" for h in HORIZONS)])
    asof = _asof_day(as_of)
    nxt = np.minimum(np.searchsorted(key, key + 1, side="left"), len(df) - 1)
    has_next = (key[nxt] == key + 1) & (day + 1 <= asof)
    out = {"slug": df["slug"].to_numpy(), "date": df["date"].to_numpy()}
    out["rel_1d"] = _relative(np.where(has_next, close[nxt] / close - 1.0, np.nan), is_graded, day)
    for h in HORIZONS:
        end, end_ok = _end_row(key, day, h)
        known = has_next & (day + h <= asof) & end_ok
        out[f"skip_rel_{h}"] = _relative(np.where(known, close[end] / close[nxt] - 1.0, np.nan),
                                         is_graded, day)
    return pd.DataFrame(out)
