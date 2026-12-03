"""Helpers for the research run: build and cache the panel, and the coverage tables.

The panel is slug, date, the PART_NAMES ranks, `excluded`, `too_thin`, `too_new`, raw
`momentum`, `risk_adjusted_return` and `dollar_volume_30` (the R19 floor input), and every
label column (including the death causes). It is read from data/prism/*.parquet only.
"""
from pathlib import Path

import pandas as pd

from prism.dmv_parts import dmv_parts
from prism.features import price_parts
from prism.grade import PART_NAMES, extra_parts, gradable, part_ranks
from prism.labels import OUT_COLS as LABEL_COLS
from prism.labels import labels
from prism.universe import daily_universe

DATA_DIR = Path("data/prism")
# Recorded from the Task 2 pull (task-2-report.md), not recomputed here: raw rows pulled,
# then rows dropped as duplicates.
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
    raw = parts[["slug", "date", "momentum", "risk_adjusted_return", "dollar_volume_30"]]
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
    """The coin set every method grades: grade.gradable."""
    return gradable(panel)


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


def death_by_cause(panel: pd.DataFrame) -> pd.DataFrame:
    """Per year, among graded rows with a known death label: deaths split into silence only,
    volume only and both."""
    g = panel[graded_mask(panel) & panel["death_180"].notna()]
    sil, vol = g["death_by_silence"].astype(bool), g["death_by_volume"].astype(bool)
    year = g["date"].dt.year
    out = pd.DataFrame({
        "known_rows": g.groupby(year).size(),
        "deaths": (sil | vol).groupby(year).sum(),
        "silence_only": (sil & ~vol).groupby(year).sum(),
        "volume_only": (vol & ~sil).groupby(year).sum(),
        "both": (sil & vol).groupby(year).sum(),
    })
    out.index.name = "year"
    return out.astype(int)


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
    return wins(sub, method, baseline, min_years)
