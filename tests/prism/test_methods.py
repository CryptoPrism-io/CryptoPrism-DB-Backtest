import numpy as np
import pandas as pd
import pytest

from prism.grade import PART_NAMES
from prism.methods import (
    M0Baseline, M1Equal, M2Fixed, M3Logistic, M4Boosted, M5Survival,
    design_matrix, _sample_weekly, _survival_target,
)

EPOCH = pd.Timestamp("1970-01-01")
START = EPOCH + pd.Timedelta(days=7 * 2610)  # 2020-01-xx, (date - epoch).days % 7 == 0
CUTOFF = pd.Timestamp("2021-12-01")
N_COINS = 40
N_DAYS = 200


def panel(dates, seed, labelled=True):
    rng = np.random.default_rng(seed)
    rows = []
    for d in dates:
        for i in range(N_COINS):
            rows.append((f"c{i}", d))
    df = pd.DataFrame(rows, columns=["slug", "date"])
    n = len(df)
    for p in PART_NAMES:
        df[p] = rng.uniform(0, 100, n)
    df.loc[rng.random(n) < 0.1, "On-chain health"] = np.nan
    df.loc[rng.random(n) < 0.1, "News tone"] = np.nan
    df["excluded"] = False
    df["momentum"] = rng.uniform(-100, 100, n)
    df["risk_adjusted_return"] = rng.uniform(-100, 100, n)
    if labelled:
        risk = 1 / (1 + np.exp((df["Drawdown"] + df["Durability"] - 100) / 15))
        bad = rng.random(n) < risk
        df["crash"] = pd.array(np.where(bad, True, rng.random(n) < 0.05), dtype="boolean")
        df["death_180"] = pd.array(bad & (rng.random(n) < 0.5), dtype="boolean")
        df["last_row_days_180"] = np.where(df["death_180"].astype(bool), rng.integers(1, 150, n), 180).astype(float)
        df["fwd_max_drawdown_90"] = 0.0
    return df


@pytest.fixture
def toy_train():
    df = panel([START + pd.Timedelta(days=k) for k in range(N_DAYS)], 1)
    df.attrs["cutoff"] = CUTOFF
    return df


@pytest.fixture
def toy_day():
    return panel([pd.Timestamp("2022-03-01")], 2, labelled=False)


@pytest.fixture
def train_with_future_rows(toy_train):
    late = panel([CUTOFF - pd.Timedelta(days=100)], 3)  # label window ends after cutoff
    out = pd.concat([toy_train, late], ignore_index=True)
    out.attrs["cutoff"] = CUTOFF
    return out


FITTED_METHODS = [M3Logistic(), M4Boosted(), M5Survival()]
ALL_METHODS = [M0Baseline(), M1Equal(), M2Fixed({p: 1.0 + i for i, p in enumerate(PART_NAMES)}), *FITTED_METHODS]


@pytest.mark.parametrize("method", ALL_METHODS)
def test_every_method_grades_zero_to_hundred_with_contributions(method, toy_train, toy_day):
    out = method.fit(toy_train).score(toy_day)
    assert len(out) == len(toy_day)
    assert out.grade.between(0, 100).all()
    assert all(set(c) <= set(PART_NAMES) | {"valuation", "momentum"} for c in out.contributions)


def test_m0_matches_todays_formula():
    day = pd.DataFrame({"slug": ["a"], "date": [pd.Timestamp("2022-01-01")],
                        "risk_adjusted_return": [20.0], "momentum": [40.0]})
    out = M0Baseline().score(day)
    assert out.grade.iloc[0] == pytest.approx(65.0)
    assert out.contributions.iloc[0] == {"valuation": pytest.approx(5.0), "momentum": pytest.approx(10.0)}


def test_m0_is_nan_when_an_input_is_nan():
    day = pd.DataFrame({"slug": ["a"], "date": [pd.Timestamp("2022-01-01")],
                        "risk_adjusted_return": [np.nan], "momentum": [40.0]})
    assert np.isnan(M0Baseline().score(day).grade.iloc[0])


@pytest.mark.parametrize("method", FITTED_METHODS)
def test_fit_never_sees_rows_after_the_cutoff(method, train_with_future_rows):
    with pytest.raises(ValueError, match="after cutoff"):
        method.fit(train_with_future_rows)


@pytest.mark.parametrize("method", FITTED_METHODS)
def test_fit_needs_a_cutoff(method, toy_train):
    toy_train.attrs.pop("cutoff")
    with pytest.raises(ValueError, match="cutoff"):
        method.fit(toy_train)


def test_fit_accepts_a_row_whose_window_ends_just_before_cutoff(toy_train):
    toy_train.attrs["cutoff"] = toy_train.date.max() + pd.Timedelta(days=181)
    M3Logistic().fit(toy_train)
    toy_train.attrs["cutoff"] = toy_train.date.max() + pd.Timedelta(days=180)
    with pytest.raises(ValueError, match="after cutoff"):
        M3Logistic().fit(toy_train)


def test_m1_and_m2_go_through_grade_and_contributions_are_weighted_ranks(toy_day):
    out = M2Fixed({p: 0.0 for p in PART_NAMES} | {"Durability": 1.0, "Drawdown": 1.0,
                                                  "Liquidity": 1.0, "Volatility": 1.0}).score(toy_day)
    c = {k: v for k, v in out.contributions.iloc[0].items() if v}  # zero-weight parts contribute 0
    assert set(c) == {"Durability", "Drawdown", "Liquidity", "Volatility"}
    assert sum(c.values()) == pytest.approx(toy_day[["Durability", "Drawdown", "Liquidity", "Volatility"]].iloc[0].mean())
    eq = M1Equal().score(toy_day)
    assert eq.grade.min() == pytest.approx(0) and eq.grade.max() == pytest.approx(100)


def test_sampling_keeps_one_row_per_coin_every_seven_days(toy_train):
    s = _sample_weekly(toy_train)
    assert ((s.date - EPOCH).dt.days % 7 == 0).all()
    assert s.date.nunique() == len(range(0, N_DAYS, 7))  # START is a multiple of 7 days from the epoch
    assert len(s) == s.date.nunique() * N_COINS


def test_design_imputes_the_days_median_and_flags_missing():
    d1, d2 = pd.Timestamp("2022-01-01"), pd.Timestamp("2022-01-02")
    df = pd.DataFrame({"date": [d1, d1, d1, d2], "Durability": [10.0, 30.0, np.nan, np.nan]})
    for p in PART_NAMES:
        if p not in df:
            df[p] = 50.0
    X = design_matrix(df)
    assert X["Durability"].tolist() == [10.0, 30.0, 20.0, 50.0]  # all-missing day falls back to 50
    assert X["Durability missing"].tolist() == [0.0, 0.0, 1.0, 1.0]


def test_survival_target_uses_last_row_days_only_for_deaths():
    df = pd.DataFrame({
        "death_180": pd.array([True, False, pd.NA], dtype="boolean"),
        "last_row_days_180": [90.0, 170.0, np.nan],
    })
    dur, event = _survival_target(df)
    assert dur.tolist() == [90.0, 180.0]
    assert event.tolist() == [1, 0]


def test_m3_weights_are_clipped_and_normalised(toy_train):
    m = M3Logistic().fit(toy_train)
    w = pd.Series(m.weights)
    assert (w >= 0).all() and w.sum() == pytest.approx(1.0)
    # the data were built so Drawdown and Durability matter most
    assert set(w.nlargest(2).index) == {"Drawdown", "Durability"}


def test_m4_grade_orders_a_weak_coin_below_a_strong_coin(toy_train, toy_day):
    day = toy_day.iloc[:2].copy()
    day.loc[day.index[0], PART_NAMES] = 95.0
    day.loc[day.index[1], PART_NAMES] = 5.0
    out = M4Boosted().fit(toy_train).score(day)
    assert out.grade.iloc[0] > out.grade.iloc[1]


def test_m5_grade_orders_a_weak_coin_below_a_strong_coin(toy_train, toy_day):
    day = toy_day.iloc[:2].copy()
    day.loc[day.index[0], PART_NAMES] = 95.0
    day.loc[day.index[1], PART_NAMES] = 5.0
    out = M5Survival().fit(toy_train).score(day)
    assert out.grade.iloc[0] > out.grade.iloc[1]


@pytest.mark.parametrize("method", ALL_METHODS)
def test_scoring_does_not_use_labels(method, toy_train, toy_day):
    m = method.fit(toy_train)
    a = m.score(toy_day)
    flipped = toy_day.assign(crash=True, death_180=True, last_row_days_180=1.0, fwd_max_drawdown_90=-0.9)
    b = m.score(flipped)
    pd.testing.assert_series_equal(a.grade, b.grade)


@pytest.mark.parametrize("method", ALL_METHODS)
def test_excluded_and_non_core_rows_get_nan_grade_and_no_contributions(method, toy_train, toy_day):
    day = toy_day.copy()
    day.loc[day.index[0], "excluded"] = True
    day.loc[day.index[1], "Liquidity"] = np.nan  # core rule fails
    out = method.fit(toy_train).score(day)
    assert out.grade.iloc[:2].isna().all()
    assert out.contributions.iloc[0] == {} and out.contributions.iloc[1] == {}
    assert out.grade.iloc[2:].between(0, 100).all()
    if method.name in ("M4", "M5"):  # percentile pool is the passing rows only
        assert out.grade.iloc[2:].min() == pytest.approx(0) and out.grade.iloc[2:].max() == pytest.approx(100)


def test_all_methods_grade_the_same_coin_set(toy_train, toy_day):
    day = toy_day.copy()
    day.loc[day.index[0], "excluded"] = True
    day.loc[day.index[1], "Liquidity"] = np.nan
    masks = {m.name: m.fit(toy_train).score(day).grade.notna().tolist() for m in ALL_METHODS}
    assert all(v == masks["M1"] for v in masks.values())


@pytest.mark.parametrize("make", [M3Logistic, M4Boosted, M5Survival])
def test_fit_ignores_index_labels(make, toy_train, toy_day):
    dup = toy_train.copy()
    dup.index = np.arange(len(dup)) % 50  # repeated labels, as after concatenating yearly frames
    dup.attrs["cutoff"] = CUTOFF
    a = make().fit(toy_train).score(toy_day)
    b = make().fit(dup).score(toy_day.set_axis(np.arange(len(toy_day)) % 5))
    np.testing.assert_allclose(a.grade.to_numpy(), b.grade.to_numpy())


@pytest.mark.parametrize("method", ALL_METHODS)
def test_thin_and_new_coins_get_no_grade_in_every_method(method, toy_train, toy_day):
    day = toy_day.assign(too_thin=False, too_new=False)
    day.loc[day.index[0], "too_thin"] = True
    day.loc[day.index[1], "too_new"] = True
    out = method.fit(toy_train).score(day)
    assert out.grade.iloc[:2].isna().all() and out.contributions.iloc[0] == {}
    assert out.grade.iloc[2:].notna().all()


def test_fitted_methods_train_only_on_gradable_rows(toy_train):
    from prism.methods import _target
    train = toy_train.assign(too_thin=False)
    train.loc[train.index[:N_COINS], "too_thin"] = True  # every coin on the first (sampled) day
    t = _target(train)
    assert t.date.min() > train.date.min()


@pytest.mark.parametrize("make", [M1Equal, M3Logistic])
def test_scoring_a_year_equals_scoring_each_day_alone(make, toy_train):
    year = panel([pd.Timestamp("2022-01-01") + pd.Timedelta(days=k) for k in range(5)], 7, labelled=False)
    year.loc[year.index[3], "Liquidity"] = np.nan
    m = make().fit(toy_train)
    whole = m.score(year)
    alone = pd.concat([m.score(d) for _, d in year.groupby("date")], ignore_index=True)
    pd.testing.assert_frame_equal(whole[["slug", "date", "grade", "confidence"]],
                                  alone[["slug", "date", "grade", "confidence"]])
    assert whole.contributions.tolist() == alone.contributions.tolist()


def test_methods_use_the_public_day_pct():
    import prism.evaluate
    import prism.grade
    import prism.methods
    assert prism.methods.day_pct is prism.grade.day_pct and prism.evaluate.day_pct is prism.grade.day_pct
    assert not hasattr(prism.methods, "_day_pct")
