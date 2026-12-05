"""Data layer: daily grades and wide close / market-cap tables, cached per panel file."""
from pathlib import Path

import pandas as pd

from prism.grade import grade
from prism.research import load_ohlcv

W = {"Liquidity": 30, "Volatility": 50, "Drawdown": 10, "Tail risk": 10}
CACHE_ROOT = Path("data/portfolio")


def daily_grades(panel: pd.DataFrame) -> pd.DataFrame:
    g = grade(panel, W)
    g = g[g["status"] == "graded"]
    return g[["slug", "date", "grade"]].reset_index(drop=True)


def wide(ohlcv: pd.DataFrame, col: str) -> pd.DataFrame:
    df = ohlcv.drop_duplicates(["slug", "date"], keep="last")
    table = df.pivot(index="date", columns="slug", values=col)
    return table.reindex(pd.date_range(table.index.min(), table.index.max(), freq="D"))


def load_inputs(panel_path: Path):
    panel_path = Path(panel_path)
    cache = CACHE_ROOT / panel_path.stem
    files = {k: cache / f"{k}.parquet" for k in ("grades", "close", "mcap")}
    if all(f.exists() and f.stat().st_mtime >= panel_path.stat().st_mtime for f in files.values()):
        return tuple(pd.read_parquet(files[k]) for k in ("grades", "close", "mcap"))
    grades = daily_grades(pd.read_parquet(panel_path))
    ohlcv = load_ohlcv()
    close, mcap = wide(ohlcv, "close"), wide(ohlcv, "market_cap")
    cache.mkdir(parents=True, exist_ok=True)
    grades.to_parquet(files["grades"])
    close.to_parquet(files["close"])
    mcap.to_parquet(files["mcap"])
    return grades, close, mcap


SPIKE, DIP, SPIKE_BACK, DIP_BACK, REVERT_DAYS = 10.0, 0.1, 2.0, 0.5, 7


def clean_prices(close: pd.DataFrame, max_passes: int = 50):
    """Replace reverting one-day spikes and dips with the last good close (a 0% day).

    Spike: close_t > 10 x the previous close and, within the next 7 days, a close below 2 x that
    previous close. Dip: close_t < previous / 10 and, within 7 days, a close above half of it.
    A 10x move that holds is kept. Passes repeat so that a spike lasting several days is removed
    day by day, each day compared with the last good close. Returns (clean, counts per slug).

    The test looks at t+1..t+7, so a bad close is filled, never left as NaN: the engine drops a
    coin with no row on a rebalance day, and a NaN would let next week's prices change a pick.
    """
    ratio = close / close.ffill().shift(1)
    cand = ((ratio > SPIKE) | (ratio < DIP)).any()
    sub = close.loc[:, cand[cand].index].copy()
    bad = pd.DataFrame(False, index=sub.index, columns=sub.columns)
    spikes = pd.Series(0, index=sub.columns)
    dips = pd.Series(0, index=sub.columns)
    for _ in range(max_passes):
        prev = sub.ffill().shift(1)
        rev = sub.iloc[::-1]
        fut_min = rev.rolling(REVERT_DAYS, min_periods=1).min().iloc[::-1].shift(-1)
        fut_max = rev.rolling(REVERT_DAYS, min_periods=1).max().iloc[::-1].shift(-1)
        spike = (sub > SPIKE * prev) & (fut_min < SPIKE_BACK * prev)
        dip = (sub < DIP * prev) & (fut_max > DIP_BACK * prev)
        if not (spike.any().any() or dip.any().any()):
            break
        spikes += spike.sum()
        dips += dip.sum()
        bad |= spike | dip
        sub = sub.mask(spike | dip)
    out = close.copy()
    out[sub.columns] = sub.where(~bad, sub.ffill())
    counts = pd.DataFrame({"spikes": spikes, "dips": dips})
    counts = counts[(counts["spikes"] + counts["dips"]) > 0].sort_index()
    return out, counts
