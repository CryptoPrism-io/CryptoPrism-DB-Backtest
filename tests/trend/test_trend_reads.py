import numpy as np
import pandas as pd
import pytest

from trend.features import OUT_COLS
from trend.reads import READ_COLS, reads

DAY = pd.Timestamp("2024-06-01")
DAY2 = pd.Timestamp("2024-06-02")
SLUGS = ["bitcoin", "alpha", "beta", "gamma"]
PANEL_COLS = ["Momentum", "Durability", "Risk-adjusted return"]


def _features(**cols):
    """One day, one row per slug; every feature column is 1..4 in slug order unless given."""
    f = pd.DataFrame({"slug": SLUGS, "date": DAY})
    for c in OUT_COLS:
        f[c] = np.arange(1.0, len(SLUGS) + 1)
    f["resid_s"] = f["resid_l"] = [np.nan, 0.001, 0.002, 0.003]
    f["information_s"] = f["information_l"] = [np.nan, 0.1, 0.2, 0.3]
    for c, v in cols.items():
        f[c] = v
    return f


def _panel():
    p = pd.DataFrame({"slug": SLUGS, "date": DAY})
    for c in PANEL_COLS:
        p[c] = [10.0, 40.0, 20.0, 30.0]
    return p


def _graded(f, ungraded=()):
    return ~f["slug"].isin(ungraded)


def _by_slug(out):
    return out.set_index("slug")


def test_output_keys_and_columns():
    f = _features()
    out = reads(f, _graded(f), _panel(), 0.67)
    assert list(out.columns) == ["slug", "date", *READ_COLS]
    assert out[["slug", "date"]].equals(f[["slug", "date"]])
    vals = out[READ_COLS].stack()
    assert ((vals >= 0) & (vals <= 100)).all()


def test_ranks_only_graded_rows():
    f = _features()
    out = _by_slug(reads(f, _graded(f, ["gamma"]), _panel(), 0.67))
    assert out.loc["gamma", READ_COLS].isna().all()
    # gamma is excluded from the ranking, so beta now tops trend_c among three rows
    assert out.loc["beta", "trend_c"] == 100.0
    assert out.loc["bitcoin", "trend_c"] == 0.0


def test_quality_rewards_steady_moves():
    # alpha: 80% up days, shallow dips; beta: 50% up days, a -40% dip
    f = _features(
        up_share_s=[0.6, 0.8, 0.5, 0.7], up_share_l=[0.6, 0.8, 0.5, 0.7],
        dip_s=[-0.10, -0.05, -0.40, -0.20], dip_l=[-0.10, -0.05, -0.40, -0.20],
    )
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert out.loc["alpha", "quality"] > out.loc["beta", "quality"]
    assert out.loc["alpha", "quality"] == 100.0
    assert out.loc["beta", "quality"] == 0.0


def test_base_vol_is_inverted():
    f = _features(vol_s=[0.05, 0.01, 0.03, 0.02], vol_l=[0.05, 0.01, 0.03, 0.02])
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert out.loc["alpha", "base_vol"] == 100.0
    assert out.loc["bitcoin", "base_vol"] == 0.0


def test_bitcoin_has_no_rar_c():
    f = _features()
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert np.isnan(out.loc["bitcoin", "rar_c"])
    assert out.loc["gamma", "rar_c"] == 100.0


def test_blend_uses_long_share():
    # alpha leads on the short window, beta on the long one
    f = _features(ret_s=[1.0, 4.0, 2.0, 3.0], ret_l=[1.0, 2.0, 4.0, 3.0])
    long_heavy = _by_slug(reads(f, _graded(f), _panel(), 0.9))
    short_heavy = _by_slug(reads(f, _graded(f), _panel(), 0.1))
    assert long_heavy.loc["beta", "trend_c"] > long_heavy.loc["alpha", "trend_c"]
    assert short_heavy.loc["alpha", "trend_c"] > short_heavy.loc["beta", "trend_c"]
    assert long_heavy["trend_c"].equals(long_heavy["base_return"])


def test_blend_falls_back_to_the_window_it_has():
    f = _features(ret_l=[1.0, np.nan, 3.0, 4.0])
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert out["trend_c"].notna().all()


def test_multi_input_read_needs_every_input():
    f = _features(adx_14=[1.0, np.nan, 3.0, 4.0], rsi_14=[np.nan, 2.0, 3.0, 4.0])
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert np.isnan(out.loc["alpha", "trend_a"])
    assert np.isnan(out.loc["bitcoin", "trend_b"])
    assert out.loc[["beta", "gamma"], ["trend_a", "trend_b"]].notna().all().all()


def test_perfect_uptrend_ranks_top_not_missing():
    # alpha never falls: no down day and no dip, so the raw ratios are NaN
    f = _features(
        ret_s=[0.1, 0.3, 0.1, 0.2], ret_l=[0.1, 0.6, 0.2, 0.3],
        downdev_s=[0.01, 0.0, 0.02, 0.01], downdev_l=[0.01, 0.0, 0.02, 0.01],
        dip_s=[-0.1, 0.0, -0.2, -0.1], dip_l=[-0.1, 0.0, -0.2, -0.1],
        sortino_s=[0.1, np.nan, 0.2, 0.3], sortino_l=[0.1, np.nan, 0.2, 0.3],
        winloss_s=[1.0, np.nan, 2.0, 3.0], winloss_l=[1.0, np.nan, 2.0, 3.0],
        common_sense_s=[0.1, np.nan, 0.2, 0.3], common_sense_l=[0.1, np.nan, 0.2, 0.3],
    )
    for stem in ["sharpe", "treynor", "information"]:
        f[f"{stem}_s"] = f[f"{stem}_l"] = [0.1, 9.0, 0.2, 0.3]
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert out.loc["alpha", "rar_a"] == 100.0
    assert out.loc["alpha", "rar_b"] == 100.0


def test_flat_coin_with_no_down_day_stays_missing():
    f = _features(
        ret_s=[0.1, 0.0, 0.1, 0.2], ret_l=[0.1, -0.1, 0.2, 0.3],
        downdev_s=[0.01, 0.0, 0.02, 0.01], downdev_l=[0.01, 0.0, 0.02, 0.01],
        sortino_s=[0.1, np.nan, 0.2, 0.3], sortino_l=[0.1, np.nan, 0.2, 0.3],
    )
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert np.isnan(out.loc["alpha", "rar_a"])


def test_dmv_baselines_rerank_panel_columns_among_graded():
    f = _features()
    p = _panel()
    p.loc[p.slug == "beta", "Durability"] = np.nan
    out = _by_slug(reads(f, _graded(f, ["alpha"]), p, 0.67))
    assert out.loc["alpha", ["base_dmv_momentum", "base_dmv_durability", "base_dmv_valuation"]].isna().all()
    assert out.loc["gamma", "base_dmv_momentum"] == 100.0
    assert out.loc["bitcoin", "base_dmv_momentum"] == 0.0
    assert np.isnan(out.loc["beta", "base_dmv_durability"])
    assert out.loc["gamma", "base_dmv_durability"] == 100.0


def test_ranks_are_per_day():
    f1 = _features()
    f2 = _features(ret_s=[4.0, 3.0, 2.0, 1.0], ret_l=[4.0, 3.0, 2.0, 1.0])
    f2["date"] = DAY2
    f = pd.concat([f1, f2], ignore_index=True)
    p = pd.concat([_panel(), _panel().assign(date=DAY2)], ignore_index=True)
    out = reads(f, _graded(f), p, 0.67)
    day2 = out[out.date == DAY2].set_index("slug")
    assert day2.loc["bitcoin", "trend_c"] == 100.0
    assert out[out.date == DAY].set_index("slug").loc["bitcoin", "trend_c"] == 0.0


def test_bitcoin_rar_b_uses_its_five_defined_ratios():
    f = _features()
    f.loc[f.slug == "alpha", ["information_s", "information_l"]] = np.nan
    out = _by_slug(reads(f, _graded(f), _panel(), 0.67))
    assert 0.0 <= out.loc["bitcoin", "rar_b"] <= 100.0
    assert np.isnan(out.loc["alpha", "rar_b"])
    assert np.isnan(out.loc["bitcoin", "rar_c"])


def test_duplicate_panel_keys_fail_loudly():
    f = _features()
    p = pd.concat([_panel(), _panel().head(1)], ignore_index=True)
    with pytest.raises(pd.errors.MergeError):
        reads(f, _graded(f), p, 0.67)
