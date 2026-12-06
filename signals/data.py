"""Sealed inputs for the signals research: raw and cleaned OHLC, grades, top-100 universe.

Raw prices (open, high, low, close) feed every decision. Cleaned prices (*_c) come from
portfolio.data.clean_prices, which looks at t+1..t+7 (Ruling P1), so they are only for fills and P&L.
"""
import inspect
import subprocess
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.data import clean_prices, daily_grades, wide
from prism.research import DATA_DIR, load_ohlcv

SEAL_DATE = pd.Timestamp("2025-11-30")
PANEL_PATH = Path("data/portfolio/panel_fixed_0.5.parquet")
CACHE_DIR = Path("data/signals/full")
UNSEAL_LOG = Path("reports/signals/unseal.log")
TOP_N = 100
DV_WINDOW, DV_MIN_ROWS = 30, 20  # same 30-day median and 20-row minimum as prism dollar_volume_30
SHORT_HISTORY_DAYS = 365
JUMP_UP, JUMP_DOWN = 10.0, 0.1
USD_CHECK_DAYS, USD_TURNOVER_RANGE = 90, (0.001, 1.0)  # BTC daily volume / market cap, when volume is USD
PRICES = ("open", "high", "low", "close")
RAW_TABLES = (*PRICES, "volume")
CACHED = (*RAW_TABLES, "universe", "shortable", "raw_jump")


@dataclass
class Inputs:
    open: pd.DataFrame
    high: pd.DataFrame
    low: pd.DataFrame
    close: pd.DataFrame
    volume: pd.DataFrame
    open_c: pd.DataFrame
    high_c: pd.DataFrame
    low_c: pd.DataFrame
    close_c: pd.DataFrame
    raw_jump: pd.DataFrame
    grades: pd.DataFrame
    universe: pd.DataFrame
    shortable: pd.DataFrame


def assert_sealed(frame) -> None:
    dates = frame["date"] if isinstance(frame, pd.DataFrame) and "date" in frame else frame.index
    if len(dates) and pd.Timestamp(dates.max()) > SEAL_DATE:
        raise ValueError(f"frame reaches {pd.Timestamp(dates.max()).date()}, past the seal {SEAL_DATE.date()}")


def raw_tables(ohlcv: pd.DataFrame) -> dict:
    """Wide raw OHLCV; a non-positive price is NaN."""
    out = {c: wide(ohlcv, c) for c in RAW_TABLES}
    for c in PRICES:
        out[c] = out[c].where(out[c] > 0)
    return out


def raw_jump(close: pd.DataFrame) -> pd.DataFrame:
    """Causal guard: raw close over the last known raw close is above 10x or below 0.1x."""
    ratio = close / close.ffill().shift(1)
    return (ratio > JUMP_UP) | (ratio < JUMP_DOWN)


def cleaned(raw: dict) -> dict:
    """Cleaned OHLC for fills and P&L.

    Close: the portfolio filter; on a replaced day the bar is flat at the cleaned close.
    Then, against the previous cleaned close (same-day and earlier data only): an open out of the
    0.1x..10x range becomes the cleaned close, and a high or low out of that range sets the day's
    high/low to the max/min of the cleaned open and close.
    """
    close_c, _ = clean_prices(raw["close"])
    replaced = raw["close"].notna() & (close_c != raw["close"])
    o, h, l = (raw[c].mask(replaced, close_c) for c in ("open", "high", "low"))
    prev = close_c.ffill().shift(1)
    o = o.mask((o > JUMP_UP * prev) | (o < JUMP_DOWN * prev), close_c)
    bad_hl = (raw["high"] > JUMP_UP * prev) | (raw["low"] < JUMP_DOWN * prev)
    h = h.mask(bad_hl, np.fmax(o, close_c))
    l = l.mask(bad_hl, np.fmin(o, close_c))
    return {"open_c": o, "high_c": h, "low_c": l, "close_c": close_c}


def dollar_volume(close: pd.DataFrame, volume: pd.DataFrame) -> pd.DataFrame:
    # The volume column is already in USD (see prism.features), so it is the dollar volume itself;
    # close x volume would weight coins by their unit price.
    return volume.where(close.notna())


def universe(close: pd.DataFrame, volume: pd.DataFrame, grades: pd.DataFrame, top_n: int = TOP_N) -> pd.DataFrame:
    """Top top_n (default 100) graded coins on t by 30-day median dollar volume (data <= t); ties by slug ascending."""
    graded = pd.Series(True, index=pd.MultiIndex.from_frame(grades[["date", "slug"]])).unstack(fill_value=False)
    graded = graded.reindex(index=close.index, columns=close.columns, fill_value=False).astype(bool)
    dv = dollar_volume(close, volume).rolling(DV_WINDOW, min_periods=DV_MIN_ROWS).median()
    score = dv.where(graded).sort_index(axis=1)
    rank = score.rank(axis=1, method="first", ascending=False)
    return (rank <= top_n).reindex(columns=close.columns)


def shortable(univ: pd.DataFrame, first_date: pd.Series) -> pd.DataFrame:
    first = first_date.reindex(univ.columns).to_numpy("datetime64[D]")
    age = univ.index.to_numpy("datetime64[D]")[:, None] - first[None, :]
    return univ & (age >= np.timedelta64(SHORT_HISTORY_DAYS, "D"))


def build_full(ohlcv: pd.DataFrame, grades: pd.DataFrame, top_n: int = TOP_N) -> dict:
    """Everything that is causal, over all dates, restricted to slugs that are ever graded."""
    ohlcv = ohlcv[ohlcv["slug"].isin(set(grades["slug"]))]
    raw = raw_tables(ohlcv)
    univ = universe(raw["close"], raw["volume"], grades, top_n)
    first = ohlcv.groupby("slug")["date"].min()
    return {**raw, "universe": univ, "shortable": shortable(univ, first),
            "raw_jump": raw_jump(raw["close"]), "grades": grades}


def check_usd_volume(ohlcv: pd.DataFrame) -> None:
    """Volume must be USD, as in data/prism (Ruling T1a): BTC's median volume / market_cap over the
    frame's last 90 days lies in 0.001..1. Volume in coins would give about 1 / price."""
    btc = ohlcv[(ohlcv["slug"] == "bitcoin") & (ohlcv["market_cap"] > 0)]
    btc = btc[btc["date"] > ohlcv["date"].max() - pd.Timedelta(days=USD_CHECK_DAYS)]
    ratio = (btc["volume"] / btc["market_cap"]).median()
    lo, hi = USD_TURNOVER_RANGE
    if not lo <= ratio <= hi:
        raise ValueError(f"bitcoin median volume / market_cap over {USD_CHECK_DAYS} days is {ratio}, "
                         f"outside {lo}..{hi}: volume is not in USD")


def inputs_from_ohlcv(ohlcv: pd.DataFrame, grades: pd.DataFrame, top_n: int = TOP_N,
                      until: pd.Timestamp | None = None) -> Inputs:
    """The one path from long OHLCV and daily grades to Inputs: build_full, then seal at `until`.

    load() runs the same two steps, with a parquet cache of build_full's tables in between.
    """
    check_usd_volume(ohlcv if until is None else ohlcv[ohlcv["date"] <= until])
    return seal(build_full(ohlcv, grades, top_n), until)


def _sources(panel_path: Path, data_dir: Path) -> list:
    return [Path(panel_path), *sorted(Path(data_dir).glob("ohlcv_*.parquet"))]


def cache_dir_for(cache_dir: Path, top_n: int) -> Path:
    """The default universe keeps the original cache folder; any other size gets its own sibling."""
    return cache_dir if top_n == TOP_N else cache_dir.with_name(f"{cache_dir.name}_top{top_n}")


def _full(panel_path: Path, data_dir: Path, cache_dir: Path, top_n: int = TOP_N) -> dict:
    """Full (unsealed) causal tables, cached; the seal is applied by load()."""
    cache_dir = cache_dir_for(cache_dir, top_n)
    files = {k: cache_dir / f"{k}.parquet" for k in (*CACHED, "grades")}
    newest = max(p.stat().st_mtime for p in _sources(panel_path, data_dir))
    if all(f.exists() and f.stat().st_mtime >= newest for f in files.values()):
        return {k: pd.read_parquet(f) for k, f in files.items()}
    full = build_full(load_ohlcv(data_dir), daily_grades(pd.read_parquet(panel_path)), top_n)
    cache_dir.mkdir(parents=True, exist_ok=True)
    for k, f in files.items():
        full[k].to_parquet(f)
    return full


def _log_unseal(log_path: Path) -> None:
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sha = "unknown"
    caller = inspect.stack()[2]
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a") as fh:
        fh.write(f"{datetime.now(timezone.utc).isoformat()}\t{sha}\t{caller.filename}:{caller.lineno} {caller.function}\n")


def seal(full: dict, until: pd.Timestamp | None) -> Inputs:
    """Trim to dates <= until, clean prices on the trimmed data, keep slugs ever in the universe."""
    t = dict(full)
    if until is not None:
        t = {k: (v[v["date"] <= until] if k == "grades" else v.loc[:until]) for k, v in t.items()}
    keep = t["universe"].columns[t["universe"].any()]
    for k in CACHED:
        t[k] = t[k][keep]
    t["grades"] = t["grades"].reset_index(drop=True)
    t.update(cleaned(t))
    return Inputs(**{f.name: t[f.name] for f in fields(Inputs)})


def load(unseal: bool = False, *, panel_path: Path = PANEL_PATH, data_dir: Path = DATA_DIR,
         cache_dir: Path = CACHE_DIR, log_path: Path = UNSEAL_LOG, top_n: int = TOP_N) -> Inputs:
    full = _full(Path(panel_path), Path(data_dir), Path(cache_dir), top_n)
    if unseal:
        _log_unseal(Path(log_path))
        return seal(full, None)
    inputs = seal(full, SEAL_DATE)
    for f in fields(Inputs):
        assert_sealed(getattr(inputs, f.name))
    return inputs
