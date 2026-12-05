"""Signals words from each coin's own price direction (raw values, not ranks)."""
import numpy as np
import pandas as pd


def _blend(features: pd.DataFrame, long_share: float) -> tuple[pd.Series, pd.Series]:
    # Plain arithmetic: NaN in either window gives NaN, with no fallback to the other window.
    ret = (1 - long_share) * features["ret_s"] + long_share * features["ret_l"]
    slope = (1 - long_share) * features["slope_s"] + long_share * features["slope_l"]
    return ret, slope


def direction(features: pd.DataFrame, long_share: float,
              strong: tuple[float, float, float, float]) -> pd.Series:
    """Word per row from the sign of the blended return and slope.

    Both > 0 is Uptrend, both < 0 is Downtrend, anything else Sideways. `strong` is
    (up_ret, up_slope, down_ret, down_slope): an Uptrend becomes Strong when return >= up_ret
    and slope >= up_slope; a Downtrend when |return| >= down_ret and |slope| >= down_slope.
    NaN when either blended value is NaN.
    """
    ret, slope = _blend(features, long_share)
    up_ret, up_slope, down_ret, down_slope = strong
    up = (ret > 0) & (slope > 0)
    down = (ret < 0) & (slope < 0)
    big_up = (ret >= up_ret) & (slope >= up_slope)
    big_down = (ret.abs() >= down_ret) & (slope.abs() >= down_slope)
    word = np.select(
        [up & big_up, up, down & big_down, down],
        ["Strong uptrend", "Uptrend", "Strong downtrend", "Downtrend"],
        default="Sideways",
    ).astype(object)
    word[(ret.isna() | slope.isna()).to_numpy()] = np.nan
    return pd.Series(word, index=features.index)


def choose_strong(features: pd.DataFrame, long_share: float,
                  years: list[int]) -> tuple[float, float, float, float]:
    """(up_ret, up_slope, down_ret, down_slope): the 80th percentiles of blended return and
    slope among rows where both are > 0, then of |return| and |slope| where both are < 0.

    Split by sign because a raw return can rise without limit but fall at most 100%, so one
    pooled cut can be out of reach for falling coins. Uses rows whose date.year is in `years`.
    There is no graded mask here: the caller passes graded rows only.
    """
    rows = features[pd.to_datetime(features["date"]).dt.year.isin(list(years))]
    ret, slope = _blend(rows, long_share)
    up = (ret > 0) & (slope > 0)
    down = (ret < 0) & (slope < 0)
    return (float(ret[up].quantile(0.8)), float(slope[up].quantile(0.8)),
            float(ret[down].abs().quantile(0.8)), float(slope[down].abs().quantile(0.8)))
