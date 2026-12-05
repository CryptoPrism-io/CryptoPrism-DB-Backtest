import numpy as np
import pandas as pd

from portfolio import ga

T = pd.Timestamp("2024-07-01")


def noise(n_days, n_coins, seed=0, vol=0.04):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-01", periods=n_days, freq="D")
    cols = [f"c{i:02d}" for i in range(n_coins)]
    return pd.DataFrame(rng.normal(0, vol, (n_days, n_coins)), index=idx, columns=cols)


def test_weights_respect_cap_and_sum_to_one():
    w, sharpe = ga.ga_weights(noise(180, 20), cap=0.15)
    assert abs(w.sum() - 1) < 1e-9
    assert (w >= 0).all() and (w <= 0.15 + 1e-9).all()
    assert np.isfinite(sharpe)


def test_ga_prefers_the_clearly_better_coin():
    r = noise(180, 12, seed=1)
    rng = np.random.default_rng(2)
    r["good"] = rng.normal(0.01, 0.005, len(r))
    w, _ = ga.ga_weights(r)
    assert w["good"] >= 0.15 - 1e-3
    assert w["good"] >= w.drop("good").mean() + 0.05


def test_same_seed_same_weights():
    r = noise(180, 15, seed=3)
    a, sa = ga.ga_weights(r, seed=7)
    b, sb = ga.ga_weights(r, seed=7)
    pd.testing.assert_series_equal(a, b)
    assert sa == sb


def test_project_meets_cap():
    w = ga.project(np.array([[0.9, 0.05, 0.05, 0, 0, 0, 0, 0]]), cap=0.15)
    assert abs(w.sum() - 1) < 1e-12 and w.max() <= 0.15 + 1e-12


def grades_on(t, slugs):
    return pd.DataFrame({"slug": slugs, "date": t, "grade": list(range(len(slugs)))})


def test_fit_reads_only_past_returns():
    r = noise(400, 10, seed=4)
    t = r.index[250]
    close = 100 * (1 + r).cumprod()
    g = grades_on(t, list(r.columns))
    s1, log1 = ga.p3([t], g, close)
    later = close.copy()
    later.loc[later.index > t] *= np.random.default_rng(9).uniform(0.5, 2, later.loc[later.index > t].shape)
    s2, log2 = ga.p3([t], g, later)
    pd.testing.assert_series_equal(s1[t], s2[t])
    assert not log1["fallback"].iloc[0]
    assert list(log1.columns) == ["date", "in_sample_sharpe", "n_coins", "fallback"]


def test_coins_without_enough_history_get_no_weight():
    r = noise(400, 10, seed=5)
    t = r.index[250]
    close = 100 * (1 + r).cumprod()
    close.loc[: t - pd.Timedelta(80, "D"), "c00"] = np.nan  # only ~80 days of history
    s, log = ga.p3([t], grades_on(t, list(r.columns)), close)
    assert "c00" not in s[t].index
    assert log["n_coins"].iloc[0] == 9


def test_fallback_when_few_coins_have_history():
    r = noise(400, 10, seed=6)
    t = r.index[250]
    close = 100 * (1 + r).cumprod()
    close.loc[: t - pd.Timedelta(60, "D"), ["c00", "c01", "c02", "c03"]] = np.nan
    s, log = ga.p3([t], grades_on(t, list(r.columns)), close)
    assert bool(log["fallback"].iloc[0])
    assert len(s[t]) == 10 and np.allclose(s[t], 0.1)
