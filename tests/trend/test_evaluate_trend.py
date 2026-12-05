import numpy as np
import pandas as pd
import pytest

from prism.evaluate import median_rank_change
from trend.evaluate import READS, verdict, year_table

DAY = pd.Timestamp("2024-06-01")
N = 12
YEARS = list(range(2018, 2027))
SCORE_COLS = sorted({c for cands, bases, *_ in READS.values() for c in [*cands, *bases, "base_return"]})


def _frames(day=DAY, **cols):
    """One day of N coins; every read column is 1..N and every label rises with it unless given."""
    slugs = [f"c{i:02d}" for i in range(N)]
    r = pd.DataFrame({"slug": slugs, "date": day})
    for c in SCORE_COLS:
        r[c] = np.arange(1.0, N + 1)
    lab = pd.DataFrame({"slug": slugs, "date": day})
    for h in (14, 28):
        lab[f"fwd_rel_{h}"] = np.linspace(-0.2, 0.2, N)
        lab[f"fwd_dip_{h}"] = np.linspace(-0.5, -0.05, N)
        lab[f"fwd_vol_{h}"] = np.linspace(0.10, 0.01, N)
    for c, v in cols.items():
        (lab if c.startswith("fwd_") else r)[c] = v
    return r, lab


def _row(t, read, column, horizon):
    out = t[(t["read"] == read) & (t["column"] == column) & (t["horizon"] == horizon)]
    assert len(out) == 1
    return out.iloc[0]


def test_common_coin_days_drop_rows_missing_any_column():
    rel = np.linspace(-0.2, 0.2, N)
    rel[0], rel[1] = rel[1], rel[0]
    mom = np.arange(1.0, N + 1)
    mom[0] = np.nan
    r, lab = _frames(base_dmv_momentum=mom, fwd_rel_14=rel)
    t = year_table(r, lab, [2024])
    for col in ["trend_a", "trend_b", "trend_c", "base_return", "base_dmv_momentum"]:
        row = _row(t, "trend", col, 14)
        assert row["n_coin_days"] == N - 1
        # Without coin c00 the swapped label no longer breaks the order.
        assert row["spearman"] == pytest.approx(1.0)
    assert _row(t, "rar", "rar_a", 14)["n_coin_days"] == N
    assert _row(t, "rar", "rar_a", 14)["spearman"] < 1.0
    assert _row(t, "quality", "quality", 14)["n_coin_days"] == N


def test_day_with_fewer_than_ten_coins_has_no_spearman():
    rel = np.linspace(-0.2, 0.2, N)
    rel[:3] = np.nan
    r, lab = _frames(fwd_rel_14=rel)
    row = _row(year_table(r, lab, [2024]), "trend", "trend_a", 14)
    assert row["n_coin_days"] == N - 3
    assert np.isnan(row["spearman"])


def test_decile_spread_is_top_minus_bottom_label():
    r, lab = _frames()
    row = _row(year_table(r, lab, [2024]), "trend", "trend_a", 28)
    rel = np.linspace(-0.2, 0.2, N)
    # 12 coins: p10 = 2.1 and p90 = 10.9, so each decile holds two coins.
    assert row["decile_spread"] == pytest.approx(np.median(rel[-2:]) - np.median(rel[:2]))


def test_decile_spread_uses_medians_so_one_bad_price_cannot_dominate():
    x = np.array([1, 1, 1, 4, 5, 6, 7, 8, 9, 12, 12, 12], dtype=float)
    rel = np.linspace(-0.2, 0.2, N)
    rel[-1] = 1000.0
    r, lab = _frames(trend_a=x, fwd_rel_28=rel)
    row = _row(year_table(r, lab, [2024]), "trend", "trend_a", 28)
    # Ties put three coins in each decile; the medians ignore the 1000.0 outlier.
    assert row["decile_spread"] == pytest.approx(rel[10] - rel[1])


def test_median_rank_change_is_pooled_and_uses_prism_helper():
    r1, l1 = _frames()
    r2, l2 = _frames(day=DAY + pd.Timedelta(days=1), trend_a=np.arange(N, 0, -1.0))
    r, lab = pd.concat([r1, r2]), pd.concat([l1, l2])
    t = year_table(r, lab, [2024])
    expect = median_rank_change(r.assign(grade=r["trend_a"])[["slug", "date", "grade"]])
    assert expect > 0
    for h in (14, 28):
        assert _row(t, "trend", "trend_a", h)["median_rank_change"] == pytest.approx(expect)
    assert _row(t, "trend", "base_return", 14)["median_rank_change"] == pytest.approx(0.0)


def test_quality_score_direction():
    # Steadier coins (higher quality) have smaller dips and lower volatility: a perfect predictor.
    r, lab = _frames()
    t = year_table(r, lab, [2024])
    for h in (14, 28):
        assert _row(t, "quality", "quality", h)["spearman"] == pytest.approx(1.0)
    r, lab = _frames(quality=np.arange(N, 0, -1.0))
    assert _row(year_table(r, lab, [2024]), "quality", "quality", 14)["spearman"] == pytest.approx(-1.0)


def test_only_requested_years_are_kept():
    r, lab = _frames()
    t = year_table(r, lab, [2023])
    assert (t["n_coin_days"] == 0).all()
    assert t["spearman"].isna().all()


# ---- verdict, on hand-written year tables ----

def _table(spec, base=0.10, mrc=None):
    """spec: {(read, column): spearman or {horizon: list of 9 yearly values}}; baselines get `base`."""
    mrc = mrc or {}
    rows = []
    for read, (cands, bases, *_) in READS.items():
        for col in dict.fromkeys([*cands, *bases, "base_return"]):
            val = spec.get((read, col), base)
            for h in (14, 28):
                ys = val.get(h) if isinstance(val, dict) else [val] * len(YEARS)
                for y, s in zip(YEARS, ys):
                    rows.append(dict(read=read, column=col, horizon=h, year=y, spearman=s,
                                     decile_spread=0.0, median_rank_change=mrc.get(col, 0.05),
                                     n_coin_days=100))
    return pd.DataFrame(rows)


def _beats(k, hi=0.20, lo=0.05):
    return [hi] * k + [lo] * (len(YEARS) - k)


def test_win_needs_six_of_nine_at_both_horizons_and_stability():
    spec = {
        ("trend", "trend_c"): {14: _beats(6), 28: _beats(6)},
        ("trend", "trend_a"): {14: _beats(9), 28: _beats(5)},
        ("trend", "trend_b"): 0.30,
    }
    v = verdict(_table(spec, mrc={"trend_b": 0.06, "base_return": 0.05, "trend_c": 0.04,
                                  "trend_a": 0.04}))["trend"]
    assert v["winners"] == ["trend_c"]
    assert v["chosen"] == "trend_c" and v["fallback"] is False
    d = v["detail"]
    assert d["trend_c"]["years_beaten"]["base_return"] == {14: 6, 28: 6}
    assert d["trend_a"]["years_beaten"]["base_dmv_momentum"] == {14: 9, 28: 5}
    assert d["trend_b"]["stable"] is False and d["trend_c"]["stable"] is True
    assert d["trend_b"]["mean_spearman"][14] == pytest.approx(0.30)


def test_equal_rank_change_is_not_stable():
    v = verdict(_table({("rar", "rar_a"): 0.30}, mrc={"rar_a": 0.05, "base_return": 0.05}))["rar"]
    assert v["detail"]["rar_a"]["stable"] is False
    assert v["winners"] == []


def test_clear_margin_keeps_simplest_unless_point_01_better():
    mrc = {"base_return": 0.05, "trend_a": 0.01, "trend_b": 0.01, "trend_c": 0.01,
           "rar_a": 0.01, "rar_b": 0.01, "rar_c": 0.01}
    near = {("trend", "trend_c"): 0.30, ("trend", "trend_a"): 0.305, ("trend", "trend_b"): 0.30}
    assert verdict(_table(near, mrc=mrc))["trend"]["chosen"] == "trend_c"

    clear = {("trend", "trend_c"): 0.30, ("trend", "trend_a"): 0.31, ("trend", "trend_b"): 0.30}
    v = verdict(_table(clear, mrc=mrc))["trend"]
    assert v["winners"] == ["trend_c", "trend_a", "trend_b"]
    assert v["chosen"] == "trend_a"

    five_years = [0.32] * 5 + [0.30] * 4
    partial = {("trend", "trend_c"): 0.30, ("trend", "trend_a"): {14: five_years, 28: [0.32] * 9}}
    assert verdict(_table(partial, mrc=mrc))["trend"]["chosen"] == "trend_c"

    both = {("rar", "rar_a"): 0.30, ("rar", "rar_c"): 0.32, ("rar", "rar_b"): 0.35}
    assert verdict(_table(both, mrc=mrc))["rar"]["chosen"] == "rar_b"


def test_no_winner_falls_back_to_baseline_and_says_so():
    v = verdict(_table({}))
    assert v["trend"] == {**v["trend"], "winners": [], "chosen": "base_return", "fallback": True}
    assert v["rar"]["chosen"] == "base_return" and v["rar"]["fallback"] is True
    assert v["quality"]["chosen"] == "base_vol" and v["quality"]["fallback"] is True
    assert set(v["trend"]["detail"]) == {"trend_a", "trend_b", "trend_c"}
