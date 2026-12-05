"""Signals words from each coin's own price direction (raw values, not ranks)."""
import numpy as np
import pandas as pd


def _blend(features: pd.DataFrame, long_share: float) -> tuple[pd.Series, pd.Series]:
    # Plain arithmetic: NaN in either window gives NaN, with no fallback to the other window.
    ret = (1 - long_share) * features["ret_s"] + long_share * features["ret_l"]
    slope = (1 - long_share) * features["slope_s"] + long_share * features["slope_l"]
    return ret, slope


def direction(features: pd.DataFrame, long_share: float,
              strong: tuple[float, float]) -> pd.Series:
    """Word per row from the sign of the blended return and slope.

    Both > 0 is Uptrend, both < 0 is Downtrend, anything else Sideways. It becomes Strong when
    |return| >= strong[0] and |slope| >= strong[1]. NaN when either blended value is NaN.
    """
    ret, slope = _blend(features, long_share)
    ret_cut, slope_cut = strong
    up = (ret > 0) & (slope > 0)
    down = (ret < 0) & (slope < 0)
    big = (ret.abs() >= ret_cut) & (slope.abs() >= slope_cut)
    word = np.select(
        [up & big, up, down & big, down],
        ["Strong uptrend", "Uptrend", "Strong downtrend", "Downtrend"],
        default="Sideways",
    ).astype(object)
    word[(ret.isna() | slope.isna()).to_numpy()] = np.nan
    return pd.Series(word, index=features.index)


def choose_strong(features: pd.DataFrame, long_share: float,
                  years: list[int]) -> tuple[float, float]:
    """80th percentile of |blended return| and |blended slope| where the two agree in sign.

    Uses rows whose date.year is in `years`. There is no graded mask here: the caller passes
    graded rows only.
    """
    rows = features[pd.to_datetime(features["date"]).dt.year.isin(list(years))]
    ret, slope = _blend(rows, long_share)
    agree = (np.sign(ret) == np.sign(slope)) & (ret != 0)
    return (float(ret[agree].abs().quantile(0.8)), float(slope[agree].abs().quantile(0.8)))
