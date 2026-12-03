"""Point-in-time price parts per (slug, date).

A value for day t reads rows with date <= t only. Windows are calendar days
(time-based rolling), because coins have gaps. Rows with close <= 0 are dropped.
Daily log return = log(close_t / close_{t-1}) only when the previous kept row is exactly 1 day earlier (R7); otherwise NaN.
"""
import numpy as np
import pandas as pd

OUT_COLS = [
    "drawdown_30", "drawdown_90", "drawdown_180", "tail_risk_180",
    "vol_30", "vol_180", "dollar_volume_30", "turnover_30",
]


def _cvar95(x: np.ndarray) -> float:
    x = x[~np.isnan(x)]
    return x[x <= np.quantile(x, 0.05)].mean()


def _one_slug(g: pd.DataFrame) -> pd.DataFrame:
    g = g.sort_values("date").drop_duplicates("date", keep="last").set_index("date")
    close = g["close"]
    out = pd.DataFrame(index=g.index)
    for n in (30, 90, 180):
        out[f"drawdown_{n}"] = close / close.rolling(f"{n}D").max() - 1.0
    # Only exact 1-day steps are daily returns; gaps / dropped days give NaN.
    ret = np.log(close).diff().where(g.index.to_series().diff().to_numpy() == np.timedelta64(1, "D"))
    out["tail_risk_180"] = ret.rolling("180D", min_periods=120).apply(_cvar95, raw=True)
    out["vol_30"] = ret.rolling("30D", min_periods=20).std()
    out["vol_180"] = ret.rolling("180D", min_periods=120).std()
    vol = g["volume"]  # volume column is already in USD
    out["dollar_volume_30"] = vol.rolling("30D", min_periods=1).median()
    mc = g["market_cap"].where(g["market_cap"] > 0)
    out["turnover_30"] = (vol / mc).rolling("30D", min_periods=1).median()
    return out


def price_parts(ohlcv: pd.DataFrame) -> pd.DataFrame:
    df = ohlcv.loc[ohlcv["close"] > 0, ["slug", "date", "close", "volume", "market_cap"]]
    pieces = []
    for slug, g in df.groupby("slug", sort=False):
        part = _one_slug(g)
        part.insert(0, "slug", slug)
        pieces.append(part.reset_index())
    if not pieces:
        return pd.DataFrame(columns=["slug", "date", *OUT_COLS])
    res = pd.concat(pieces, ignore_index=True)
    res[OUT_COLS] = res[OUT_COLS].replace([np.inf, -np.inf], np.nan)
    return res[["slug", "date", *OUT_COLS]]
