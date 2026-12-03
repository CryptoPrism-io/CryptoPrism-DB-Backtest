"""Helpers for the research run: build and cache the panel, and the coverage tables.

The panel is slug, date, the PART_NAMES ranks, `excluded`, raw `momentum` and
`risk_adjusted_return`, and every label column. It is read from data/prism/*.parquet only.
"""
from pathlib import Path

import pandas as pd

from prism.dmv_parts import dmv_parts
from prism.features import price_parts
from prism.grade import PART_NAMES, extra_parts, part_ranks
from prism.labels import OUT_COLS as LABEL_COLS
from prism.labels import labels
from prism.universe import daily_universe

DATA_DIR = Path("data/prism")
# Task 2 loader counts (task-2-report.md): raw rows pulled, then rows dropped as duplicates.
LOADER_DROPS = {
    "ohlcv": {"raw_rows": 2_709_923, "dupes_dropped": 7_931, "kept": 2_701_992},
    "pit_dmv": {"raw_rows": 2_593_976, "dupes_dropped": 0, "kept": 2_593_976},
    "news": {"raw_rows": 47_768, "dupes_dropped": 0, "kept": 47_768},
    "onchain": {"raw_rows": 2_828, "dupes_dropped": 0, "kept": 2_828},
}


def _concat(pattern: str, data_dir: Path) -> pd.DataFrame:
    files = sorted(data_dir.glob(pattern))
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def load_ohlcv(data_dir: Path = DATA_DIR) -> pd.DataFrame:
    return _concat("ohlcv_*.parquet", data_dir)


def build_panel(ohlcv: pd.DataFrame, pit: pd.DataFrame, onchain: pd.DataFrame, news: pd.DataFrame,
                long_share: float) -> pd.DataFrame:
    as_of = ohlcv["date"].max()
    universe = daily_universe(ohlcv)
    parts = price_parts(ohlcv)
    parts = parts.merge(dmv_parts(pit), on=["slug", "date"], how="left")
    extras = extra_parts(onchain, news, universe, set(ohlcv["slug"]))
    parts = parts.merge(extras, on=["slug", "date"], how="left")
    ranks = part_ranks(parts, universe, long_share)
    raw = parts[["slug", "date", "momentum", "risk_adjusted_return"]]
    panel = ranks.merge(raw, on=["slug", "date"], how="left")
    panel = panel.merge(labels(ohlcv, as_of), on=["slug", "date"], how="left")
    return panel.sort_values(["date", "slug"]).reset_index(drop=True)


def load_panel(long_share: float, data_dir: Path = DATA_DIR) -> pd.DataFrame:
    """Cached panel at data/prism/panel_<long_share>.parquet; built from the parquet files if absent."""
    cache = data_dir / f"panel_{long_share}.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    panel = build_panel(load_ohlcv(data_dir), _concat("pit_dmv_*.parquet", data_dir),
                        pd.read_parquet(data_dir / "onchain.parquet"),
                        pd.read_parquet(data_dir / "news.parquet"), long_share)
    # nullable-boolean label columns survive parquet as is
    panel.to_parquet(cache)
    return panel


def graded_mask(panel: pd.DataFrame) -> pd.Series:
    """Not excluded and the core-parts rule met (the coin set every method grades)."""
    from prism.grade import core_met
    return ~panel["excluded"].astype(bool) & core_met(panel[PART_NAMES].notna())


def coverage_by_year(panel: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Per year: graded coins, part presence among graded rows, and label shares among graded rows."""
    g = panel[graded_mask(panel)]
    year = g["date"].dt.year
    coins = g.groupby(year)["slug"].nunique().rename("graded_coins").to_frame()
    coins["graded_rows"] = g.groupby(year).size()
    presence = g[PART_NAMES].notna().groupby(year).mean()
    shares = pd.DataFrame({
        c: g[c].astype("float").groupby(year).mean() for c in ("crash", "death_180", "left_list_180")
    })
    return {"coins": coins, "presence": presence, "label_shares": shares}


def top_by_volume(ohlcv: pd.DataFrame, panel: pd.DataFrame, n: int = 30) -> dict[str, pd.DataFrame]:
    """The n highest-median-volume slugs among excluded and among kept (graded set) slugs."""
    ex_slugs = set(panel.loc[panel["excluded"].astype(bool), "slug"])
    kept_slugs = set(panel.loc[graded_mask(panel), "slug"])
    vol = ohlcv.groupby("slug").agg(symbol=("symbol", "last"), median_volume=("volume", "median"),
                                    days=("date", "size"), last_close=("close", "last"))
    return {
        "excluded": vol.loc[vol.index.isin(ex_slugs)].nlargest(n, "median_volume"),
        "kept": vol.loc[vol.index.isin(kept_slugs - ex_slugs)].nlargest(n, "median_volume"),
    }


def bad_slug_count(frames: dict[str, pd.DataFrame]) -> pd.Series:
    """Rows per frame whose slug is NaN or one of the literal strings "NA", "null", "NaN", "None", ""."""
    literal = {"NA", "null", "NaN", "None", ""}
    return pd.Series({k: int(v["slug"].isna().sum() + v["slug"].isin(literal).sum()) for k, v in frames.items()})


def wins_since(results: pd.DataFrame, method: str, first_year: int, min_years: int, baseline: str = "M0") -> dict:
    """Sensitivity: the win rule on years >= first_year only, needing min_years beaten on both outcomes."""
    from prism.evaluate import wins
    sub = results[results["year"] >= first_year]
    out = wins(sub, method, baseline)
    out["wins"] = bool(out["years_beaten_crash"] >= min_years and out["years_beaten_death"] >= min_years and out["stable"])
    return out
