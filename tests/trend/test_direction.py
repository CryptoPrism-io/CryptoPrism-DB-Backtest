import numpy as np
import pandas as pd

from trend.direction import choose_strong, direction


def _f(ret_s, ret_l, slope_s, slope_l, dates=None):
    n = len(ret_s)
    return pd.DataFrame({
        "date": pd.to_datetime(dates if dates is not None else ["2020-01-01"] * n),
        "ret_s": ret_s, "ret_l": ret_l, "slope_s": slope_s, "slope_l": slope_l,
    })


def test_words_follow_actual_direction_not_rank():
    f = _f([-0.01, -0.2, -0.05, -0.5], [-0.02, -0.1, -0.3, -0.4],
           [-0.001, -0.01, -0.005, -0.02], [-0.002, -0.01, -0.01, -0.03])
    words = direction(f, 0.5, (0.3, 0.015, 0.3, 0.015))
    assert set(words) <= {"Downtrend", "Strong downtrend"}
    assert list(words) == ["Downtrend", "Downtrend", "Downtrend", "Strong downtrend"]


def test_disagreement_is_sideways():
    f = _f([0.1, -0.1, 0.0], [0.1, -0.1, 0.0], [-0.01, 0.01, 0.01], [-0.01, 0.01, 0.01])
    assert list(direction(f, 0.5, (0.0, 0.0, 0.0, 0.0))) == ["Sideways"] * 3


def test_strong_needs_size_and_agreement():
    f = _f([0.5, 0.5, 0.05, -0.5], [0.5, 0.5, 0.05, -0.5],
           [0.05, 0.001, 0.05, -0.05], [0.05, 0.001, 0.05, -0.05])
    words = direction(f, 0.5, (0.4, 0.04, 0.4, 0.04))
    assert list(words) == ["Strong uptrend", "Uptrend", "Uptrend", "Strong downtrend"]


def test_nan_in_either_window_gives_nan():
    f = _f([0.1, 0.1], [np.nan, 0.1], [0.1, np.nan], [0.1, 0.1])
    assert direction(f, 0.5, (0.0, 0.0, 0.0, 0.0)).isna().all()


def test_falling_coin_reaches_strong_downtrend_when_up_cut_is_out_of_reach():
    # Up cut 1.7 (a 170% rise) is impossible for a fall; the down cut is checked on its own.
    f = _f([-0.6, -0.6, 0.6], [-0.6, -0.6, 0.6], [-0.03, -0.001, 0.03], [-0.03, -0.001, 0.03])
    words = direction(f, 0.5, (1.7, 0.02, 0.5, 0.02))
    assert list(words) == ["Strong downtrend", "Downtrend", "Uptrend"]


def test_choose_strong_uses_only_the_given_years():
    dates = ["2015-06-01"] * 5 + ["2016-06-01"] * 2 + ["2020-06-01"] * 3
    r = [0.1, 0.2, 0.3, 0.4, 0.5, -0.6, -0.2, 9.0, -9.0, 9.0]
    s = [0.01, 0.02, 0.03, 0.04, 0.05, -0.06, -0.02, 9.0, -9.0, 9.0]
    f = _f(r, r, s, s, dates)
    up_ret, up_slope, down_ret, down_slope = choose_strong(f, 0.3, [2014, 2015, 2016, 2017])
    assert np.isclose(up_ret, np.quantile([0.1, 0.2, 0.3, 0.4, 0.5], 0.8))
    assert np.isclose(up_slope, np.quantile([0.01, 0.02, 0.03, 0.04, 0.05], 0.8))
    assert np.isclose(down_ret, np.quantile([0.2, 0.6], 0.8))
    assert np.isclose(down_slope, np.quantile([0.02, 0.06], 0.8))


def test_choose_strong_splits_up_and_down_rows():
    r = [0.1, 0.2, 3.0, -0.1, -0.3]
    s = [0.01, 0.02, 0.3, -0.01, -0.03]
    up_ret, _, down_ret, _ = choose_strong(_f(r, r, s, s), 0.5, [2020])
    assert np.isclose(up_ret, np.quantile([0.1, 0.2, 3.0], 0.8))
    assert np.isclose(down_ret, np.quantile([0.1, 0.3], 0.8))


def test_choose_strong_drops_disagreeing_rows():
    r = [0.1, 0.2, 5.0]
    s = [0.1, 0.2, -5.0]
    up_ret, *_ = choose_strong(_f(r, r, s, s), 0.5, [2020])
    assert np.isclose(up_ret, np.quantile([0.1, 0.2], 0.8))
