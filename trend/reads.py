"""Rebuilt DMV reads tested on price history (Trend, Trend quality, Risk-adjusted return)."""
import pandas as pd

from prism.grade import gradable

MIN_TREND_DAYS = 90  # days since the slug's first OHLCV row


def graded_for_trend(panel: pd.DataFrame, ohlcv: pd.DataFrame) -> pd.Series:
    """Prism-graded and at least MIN_TREND_DAYS since the slug's first OHLCV row.

    Prism's `too_new` is a 30-day rule, so the 90-day history comes from `ohlcv`.
    A slug absent from `ohlcv` is not graded.
    """
    first = pd.to_datetime(ohlcv["date"]).groupby(ohlcv["slug"]).min()
    days = (pd.to_datetime(panel["date"]) - panel["slug"].map(first)).dt.days
    return gradable(panel) & (days >= MIN_TREND_DAYS).fillna(False)
