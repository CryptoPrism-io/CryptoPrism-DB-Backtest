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
