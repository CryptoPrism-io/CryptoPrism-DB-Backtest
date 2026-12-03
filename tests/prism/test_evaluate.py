import numpy as np
import pandas as pd
import pytest

from prism.evaluate import train_cutoff, walk_forward, wins
from prism.grade import PART_NAMES
from prism.methods import M0Baseline, M1Equal


def results(method_aucs_crash, method_aucs_death, stab_m, stab_base):
    """Hand-built results frame: M0 has auc 0.5 every year, M1 the given aucs."""
    years = list(range(2018, 2027))
    rows = []
    for y, c, d in zip(years, method_aucs_crash, method_aucs_death):
        rows.append(dict(method="M1", year=y, auc_crash=c, auc_death=d, median_daily_rank_change=stab_m))
        rows.append(dict(method="M0", year=y, auc_crash=0.5, auc_death=0.5, median_daily_rank_change=stab_base))
    return pd.DataFrame(rows)


HI, LO = 0.6, 0.4
SIX = [HI] * 6 + [LO] * 3
FIVE = [HI] * 5 + [LO] * 4
NINE = [HI] * 9


def test_embargo_keeps_label_windows_out_of_the_test_year():
    # R20: the cutoff is 1 Jan of the test year; the 180-day gap comes from the training filter only.
    assert train_cutoff(2019) == pd.Timestamp("2019-01-01")


def test_last_training_date_is_180_days_before_the_test_year():
    seen = []

    class Spy:
        name = "S"

        def fit(self, train):
            seen.append(train["date"].max())
            return self

        def score(self, frame):
            return M1Equal().score(frame)

    p = _panel(pd.date_range("2018-01-01", "2019-03-31"), n_coins=3)
    walk_forward(p, [Spy()], years=[2019])
    assert seen == [pd.Timestamp("2018-07-04")]  # 2018-07-04 + 180 days = 2018-12-31


def test_empty_training_frame_raises_a_clear_error():
    class NeedsTraining:
        name = "N"

        def fit(self, train):
            return self

        def score(self, frame):
            return M1Equal().score(frame)

    p = _panel(pd.date_range("2019-01-01", "2019-03-31"))
    with pytest.raises(ValueError, match="no training rows"):
        walk_forward(p, [NeedsTraining()], years=[2019])


def test_unfitted_methods_run_without_training_rows():
    p = _panel(pd.date_range("2019-01-01", "2019-03-31"))
    r = walk_forward(p, [M0Baseline(), M1Equal()], years=[2019])
    assert len(r) == 2


def test_win_needs_six_of_nine_on_both_outcomes_and_stability():
    assert wins(results(SIX, SIX, 5.0, 5.0), "M1")["wins"]
    assert not wins(results(SIX, FIVE, 5.0, 5.0), "M1")["wins"]
    assert not wins(results(NINE, NINE, 6.0, 5.0), "M1")["wins"]
    r = wins(results(SIX, FIVE, 5.0, 5.0), "M1")
    assert (r["years_beaten_crash"], r["years_beaten_death"], r["stable"]) == (6, 5, True)


def test_ties_are_not_beaten():
    r = wins(results([0.5] * 9, [0.5] * 9, 5.0, 5.0), "M1")
    assert r["years_beaten_crash"] == 0 and r["years_beaten_death"] == 0


def test_beaten_counts_only_years_where_both_have_the_metric():
    res = results(NINE, NINE, 5.0, 5.0)
    res.loc[(res.method == "M1") & (res.year < 2021), "auc_crash"] = np.nan
    assert wins(res, "M1")["years_beaten_crash"] == 6


def _panel(days, n_coins=12, seed=0, label_cutoff=None):
    rng = np.random.default_rng(seed)
    df = pd.DataFrame([(f"c{i}", d) for d in days for i in range(n_coins)], columns=["slug", "date"])
    n = len(df)
    for p in PART_NAMES:
        df[p] = rng.uniform(0, 100, n)
    df["excluded"] = False
    df["momentum"] = rng.uniform(-100, 100, n)
    df["risk_adjusted_return"] = rng.uniform(-100, 100, n)
    df["crash"] = pd.array(rng.random(n) < 0.3, dtype="boolean")
    df["death_180"] = pd.array(rng.random(n) < 0.2, dtype="boolean")
    df["fwd_max_drawdown_90"] = rng.uniform(-0.9, 0, n)
    if label_cutoff is not None:
        late = df["date"] >= label_cutoff
        df.loc[late, "crash"] = pd.NA
        df.loc[late, "death_180"] = pd.NA
        df.loc[late, "fwd_max_drawdown_90"] = np.nan
    return df


def test_2026_counts_only_days_with_known_labels():
    days = pd.date_range("2025-12-01", "2026-03-31")
    cut = pd.Timestamp("2026-02-01")
    p = _panel(days, label_cutoff=cut)
    r = walk_forward(p, [M1Equal()], years=[2026])
    expected = ((pd.Timestamp("2026-01-01") <= days) & (days < cut)).sum()
    assert r.n_days.iloc[0] == expected
    assert r.n_coins.iloc[0] == 12
    assert list(r["method"]) == ["M1"] and list(r["year"]) == [2026]


def test_fitted_method_never_sees_rows_inside_the_embargo():
    seen = []

    class Spy:
        name = "S"

        def fit(self, train):
            seen.append((train["date"].max(), train.attrs["cutoff"], len(train)))
            return self

        def score(self, frame):
            return M1Equal().score(frame)

    p = _panel(pd.date_range("2016-06-01", "2019-12-31", freq="3D"))
    walk_forward(p, [Spy()], years=[2018, 2019])
    assert len(seen) == 2  # one fit per (method, year)
    for (mx, cut, n), y in zip(seen, [2018, 2019]):
        assert cut == train_cutoff(y)
        assert n > 0
        assert mx + pd.Timedelta(days=180) < cut


def test_auc_direction_healthy_above_crashing_is_one():
    class Perfect:
        needs_training = False
        name = "P"

        def fit(self, train):
            return self

        def score(self, frame):
            out = frame[["slug", "date"]].copy()
            out["grade"] = np.where(frame["crash"].astype(bool), 10.0, 90.0) + np.arange(len(frame)) * 1e-6
            out["confidence"] = 1.0
            out["contributions"] = [{}] * len(frame)
            return out

    p = _panel(pd.date_range("2019-01-01", "2019-03-31"), n_coins=30)
    r = walk_forward(p, [Perfect()], years=[2019])
    assert r.auc_crash.iloc[0] == pytest.approx(1.0)


def test_stability_on_a_two_day_example():
    class Fixed:
        needs_training = False
        name = "F"

        def fit(self, train):
            return self

        def score(self, frame):
            out = frame[["slug", "date"]].copy()
            g = {("a", 1): 10, ("b", 1): 20, ("c", 1): 30, ("a", 2): 30, ("b", 2): 20, ("c", 2): 10, ("d", 2): 40}
            out["grade"] = [g[(s, d.day)] for s, d in zip(frame["slug"], frame["date"])]
            out["confidence"] = 1.0
            out["contributions"] = [{}] * len(frame)
            return out

    rows = [("a", 1), ("b", 1), ("c", 1), ("a", 2), ("b", 2), ("c", 2), ("d", 2)]
    df = pd.DataFrame({"slug": [s for s, _ in rows], "date": [pd.Timestamp(2019, 1, d) for _, d in rows]})
    for p in PART_NAMES:
        df[p] = 50.0
    df["excluded"] = False
    df["momentum"] = 0.0
    df["risk_adjusted_return"] = 0.0
    df["crash"] = pd.array([True, False, False, True, False, False, False], dtype="boolean")
    df["death_180"] = pd.array([False] * 7, dtype="boolean")
    df["fwd_max_drawdown_90"] = 0.0
    r = walk_forward(df, [Fixed()], years=[2019])
    # day 1 pct: a 0, b 50, c 100. day 2 pct: c 0, b 33.33, a 66.67, d 100.
    # changes: a |66.67-0|, b |33.33-50|, c |0-100| -> median 66.67
    assert r.median_daily_rank_change.iloc[0] == pytest.approx(200 / 3)
    assert r.n_coins.iloc[0] == 4 and r.n_days.iloc[0] == 2


def test_daily_deciles_and_year_mean():
    # one day, 10 coins graded 0..9 by M1-like spy; bottom = grade <= 10th pct
    class Ident:
        needs_training = False
        name = "I"

        def fit(self, train):
            return self

        def score(self, frame):
            out = frame[["slug", "date"]].copy()
            out["grade"] = frame["momentum"].to_numpy()
            out["confidence"] = 1.0
            out["contributions"] = [{}] * len(frame)
            return out

    n = 11
    df = pd.DataFrame({"slug": [f"c{i}" for i in range(n)], "date": pd.Timestamp("2019-05-01")})
    for p in PART_NAMES:
        df[p] = 50.0
    df["excluded"] = False
    df["momentum"] = np.arange(n, dtype=float)  # 10th pct = 1.0, 90th = 9.0
    df["risk_adjusted_return"] = 0.0
    df["crash"] = pd.array([True, True] + [False] * 8 + [False], dtype="boolean")
    df["death_180"] = pd.array([False] * 10 + [True], dtype="boolean")
    df["fwd_max_drawdown_90"] = -np.arange(n, dtype=float)
    r = walk_forward(df, [Ident()], years=[2019]).iloc[0]
    assert r.crash_rate_bottom == pytest.approx(1.0)  # grades 0,1 both crashed
    assert r.crash_rate_top == pytest.approx(0.0)
    assert r.death_rate_top == pytest.approx(0.5)  # grades 9,10 -> one died
    assert r.death_rate_bottom == pytest.approx(0.0)
    assert r.spearman_grade_vs_fwd_dd == pytest.approx(-1.0)


def test_stable_is_na_not_false_when_a_median_is_nan():
    r = wins(results(NINE, NINE, np.nan, 5.0), "M1")
    assert r["stable"] is pd.NA and r["wins"] is False
    from prism.research import wins_since
    r2 = wins_since(results(NINE, NINE, np.nan, 5.0), "M1", 2019, 5)
    assert r2["stable"] is pd.NA and r2["wins"] is False


def test_death_auc_by_cause_and_above_the_floor():
    class Ident:
        needs_training = False
        name = "I"

        def fit(self, train):
            return self

        def score(self, frame):
            out = frame[["slug", "date"]].copy()
            out["grade"] = frame["momentum"].to_numpy()
            out["confidence"] = 1.0
            out["contributions"] = [{}] * len(frame)
            return out

    # grades 0..5: silence deaths at 0 and 1, a volume death at 5, survivors at 2, 3, 4
    n = 6
    df = pd.DataFrame({"slug": [f"c{i}" for i in range(n)], "date": pd.Timestamp("2019-05-01")})
    for p in PART_NAMES:
        df[p] = 50.0
    df["excluded"] = False
    df["momentum"] = np.arange(n, dtype=float)
    df["risk_adjusted_return"] = 0.0
    sil = [True, True, False, False, False, False]
    vol = [False, False, False, False, False, True]
    df["death_by_silence"] = pd.array(sil, dtype="boolean")
    df["death_by_volume"] = pd.array(vol, dtype="boolean")
    df["death_180"] = pd.array([a or b for a, b in zip(sil, vol)], dtype="boolean")
    df["crash"] = pd.array([False] * n, dtype="boolean")
    df["fwd_max_drawdown_90"] = 0.0
    # c1 (a silence death) is under twice the floor on day t
    df["dollar_volume_30"] = [1e6, 15_000.0, 1e6, 1e6, 1e6, 1e6]
    r = walk_forward(df, [Ident()], years=[2019]).iloc[0]
    assert r.auc_death_silence == pytest.approx(1.0)
    assert r.auc_death_volume == pytest.approx(0.0)
    assert r.auc_death_above_floor == pytest.approx(r.auc_death)
    # without c1: deaths c0 (grade 0) and c5 (grade 5) vs survivors 2, 3, 4 -> AUC 0.5
    assert r.auc_death_above_2x_floor == pytest.approx(0.5)
