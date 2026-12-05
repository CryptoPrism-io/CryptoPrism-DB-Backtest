"""Forward labels (what happened next) per (slug, date) for the rebuilt Trend research.

A label for day t reads rows AFTER t; labels are targets, never inputs. Windows are calendar
days over each coin's own rows with close > 0; a duplicate date keeps the later input row.
For h in {14, 28}, every label is NaN when t+h > as_of or its minimum is not met. NaN, never 0.

End-row rule (all three labels): the horizon end row is the last row dated <= t+h, and it only
counts when it is dated t+h or within the final 2 days before it (t+h-2 .. t+h). A coin whose
rows stop earlier has an unknown outcome, not a short one.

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


def forward_labels(ohlcv: pd.DataFrame, graded: pd.DataFrame, as_of: pd.Timestamp) -> pd.DataFrame:
    df = ohlcv.loc[ohlcv["close"] > 0, ["slug", "date", "close"]]
    df = df.sort_values(["slug", "date"]).drop_duplicates(["slug", "date"], keep="last")
    df = df.reset_index(drop=True)
    if df.empty:
        return pd.DataFrame(columns=["slug", "date", *OUT_COLS])
    n = len(df)
    sid = pd.factorize(df["slug"])[0].astype(np.int64)
    day = _days(df["date"])
    close = df["close"].to_numpy(float)
    asof = int(np.datetime64(pd.Timestamp(as_of), "D").astype(np.int64))
    key = sid * 10_000_000 + day  # strictly increasing; day < 1e7

    ret = np.full(n, np.nan)
    step1 = np.r_[False, (sid[1:] == sid[:-1]) & (day[1:] - day[:-1] == 1)]
    ret[1:] = np.where(step1[1:], np.log(close[1:] / close[:-1]), np.nan)

    g = df[["slug", "date"]].merge(
        graded[["slug", "date", "graded"]].drop_duplicates(["slug", "date"], keep="last"),
        on=["slug", "date"], how="left")
    is_graded = g["graded"].fillna(False).to_numpy(bool)

    out = {"slug": df["slug"].to_numpy(), "date": df["date"].to_numpy()}
    for h in HORIZONS:
        end = np.searchsorted(key, key + h, side="right") - 1
        known = (day + h <= asof) & (day[end] >= day + h - END_TOLERANCE)
        fwd = np.where(known, close[end] / close - 1.0, np.nan)

        ref = pd.Series(np.where(is_graded, fwd, np.nan))
        med = ref.groupby(day).transform("median").to_numpy()
        out[f"fwd_rel_{h}"] = fwd - med

        dip = _forward_dip(sid, day, close, h)
        out[f"fwd_dip_{h}"] = np.where(known, dip, np.nan)

        vol = _forward_vol(sid, day, ret, h, MIN_RET_ROWS[h])
        out[f"fwd_vol_{h}"] = np.where(day + h <= asof, vol, np.nan)
    return pd.DataFrame(out)[["slug", "date", *OUT_COLS]]
