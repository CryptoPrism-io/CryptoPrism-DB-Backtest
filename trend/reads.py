"""Rebuilt DMV reads tested on price history (Trend, Trend quality, Risk-adjusted return)."""
import numpy as np
import pandas as pd

from prism.grade import blend, day_pct, gradable
from trend.features import BENCHMARK, WINDOWS

MIN_TREND_DAYS = 90  # days since the slug's first OHLCV row


def graded_for_trend(panel: pd.DataFrame, ohlcv: pd.DataFrame) -> pd.Series:
    """Prism-graded and at least MIN_TREND_DAYS since the slug's first OHLCV row.

    Prism's `too_new` is a 30-day rule, so the 90-day history comes from `ohlcv`.
    A slug absent from `ohlcv` is not graded.
    """
    first = pd.to_datetime(ohlcv["date"]).groupby(ohlcv["slug"]).min()
    days = (pd.to_datetime(panel["date"]) - panel["slug"].map(first)).dt.days
    return gradable(panel) & (days >= MIN_TREND_DAYS).fillna(False)


RATIOS = ["sortino", "sharpe", "treynor", "common_sense", "information", "winloss"]
DMV_BASELINES = {
    "base_dmv_momentum": "Momentum",
    "base_dmv_durability": "Durability",
    "base_dmv_valuation": "Risk-adjusted return",
}
READ_COLS = [
    "trend_a", "trend_b", "trend_c", "quality", "rar_a", "rar_b", "rar_c",
    "base_return", "base_vol", *DMV_BASELINES,
]


def _perfect_uptrends(features: pd.DataFrame) -> pd.DataFrame:
    """Ruling T2c: a rising window with no down day (or no dip) has an undefined ratio but is
    the strongest trend, so it ranks top (+inf) instead of dropping out."""
    f = features.copy()
    for k in WINDOWS:
        rising = f[f"ret_{k}"] > 0
        for stem, gate in (("sortino", "downdev"), ("winloss", "downdev"), ("common_sense", "dip")):
            col = f"{stem}_{k}"
            f.loc[f[col].isna() & (f[f"{gate}_{k}"] == 0) & rising, col] = np.inf
    return f


def reads(features: pd.DataFrame, graded: pd.Series, panel: pd.DataFrame,
          long_share: float) -> pd.DataFrame:
    """Candidate and baseline reads keyed (slug, date), each a per-day 0-100 percentile among
    graded rows (NaN elsewhere). A short/long pair is ranked per window and blended with
    `prism.grade.blend` (which falls back to the window that exists); a read with several
    inputs is the mean of their ranks, NaN when any input is NaN, then re-ranked.

    Known flaw, kept so the verdict reproduces: trend_a ranks adx_14 unsigned. ADX measures
    trend strength with no direction, so a strong downtrend raises trend_a. A production port
    must sign it by direction, e.g. adx * sign(+DI - -DI)."""
    f = _perfect_uptrends(features)
    date = f["date"]
    graded = graded.astype(bool)

    def rank(values: pd.Series) -> pd.Series:
        return day_pct(values.where(graded), date)

    def blended(stem: str) -> pd.Series:
        return blend(rank(f[f"{stem}_s"]), rank(f[f"{stem}_l"]), long_share)

    def combine(*inputs: pd.Series) -> pd.Series:
        return rank(pd.concat(inputs, axis=1).mean(axis=1, skipna=False))

    out = f[["slug", "date"]].copy()
    out["trend_a"] = combine(blended("ret"), blended("slope"), rank(f["adx_14"]))
    out["trend_b"] = combine(*(rank(f[c]) for c in ["macd_hist", "rsi_14", "aroon_osc_25", "supertrend_dir"]))
    out["trend_c"] = combine(blended("ret"))
    # dip <= 0, so ranking it directly puts the shallowest dip on top
    out["quality"] = combine(blended("up_share"), blended("dip"))
    out["rar_a"] = combine(blended("sortino"))
    ratios = pd.concat({r: blended(r) for r in RATIOS}, axis=1)
    # Information is undefined for the benchmark against itself, so Bitcoin averages the other five.
    mean_ratio = ratios.mean(axis=1, skipna=False).where(
        f["slug"] != BENCHMARK, ratios.drop(columns="information").mean(axis=1, skipna=False))
    out["rar_b"] = rank(mean_ratio)
    out["rar_c"] = combine(blended("resid"))
    out["base_return"] = out["trend_c"]
    out["base_vol"] = 100.0 - combine(blended("vol"))

    pillars = f[["slug", "date"]].merge(
        panel[["slug", "date", *DMV_BASELINES.values()]], on=["slug", "date"], how="left", validate="many_to_one")
    for name, col in DMV_BASELINES.items():
        out[name] = rank(pd.Series(pillars[col].to_numpy(), index=f.index))
    return out[["slug", "date", *READ_COLS]]
