import numpy as np
import pandas as pd

from portfolio import strategies as s

T0 = pd.Timestamp("2024-01-01")


def mk(n, t=T0, grades=None):
    slugs = [f"c{i:02d}" for i in range(n)]
    g = grades if grades is not None else list(range(n))
    return pd.DataFrame({"slug": slugs, "date": t, "grade": g})


def test_p1_takes_top25_by_grade():
    w = s.p1([T0], mk(40))[T0]
    assert set(w.index) == {f"c{i:02d}" for i in range(15, 40)}
    assert np.isclose(w.sum(), 1) and np.allclose(w, 0.04)


def test_c1_takes_bottom25():
    w = s.c1([T0], mk(40))[T0]
    assert set(w.index) == {f"c{i:02d}" for i in range(25)}


def test_fewer_than_25_graded_takes_all():
    assert len(s.p1([T0], mk(10))[T0]) == 10
    assert len(s.c2([T0], mk(10), 1)[T0]) == 10
    assert s.p1([T0 + pd.Timedelta(days=7)], mk(10)) == {}


def test_ties_break_by_slug():
    w = s.p1([T0], mk(30, grades=[5] * 30))[T0]
    assert set(w.index) == {f"c{i:02d}" for i in range(25)}


def test_b3_ranks_graded_by_mcap_and_skips_pegged():
    g = mk(15)
    caps = {f"c{i:02d}": float(i + 1) for i in range(15)}
    caps["tether"] = 1e12  # not graded
    mcap = pd.DataFrame([caps], index=[T0])
    w3 = s.b3([T0], g, mcap)[T0]
    assert set(w3.index) == {f"c{i:02d}" for i in range(5, 15)}
    assert "tether" not in w3.index
    w4 = s.b4([T0], g, mcap)[T0]
    assert np.isclose(w4.sum(), 1)
    assert np.isclose(w4["c14"] / w4["c05"], 15 / 6)


def test_p2_weights_proportional_to_grade():
    w = s.p2([T0], mk(30))[T0]
    assert np.isclose(w.sum(), 1)
    assert np.isclose(w["c29"] / w["c05"], 29 / 5)
    z = s.p2([T0], mk(30, grades=[0] * 30))[T0]
    assert np.allclose(z, 1 / 25)


def test_p4_only_rebalances_yearly():
    days = s.rebalance_days(pd.Timestamp("2023-12-18"), pd.Timestamp("2025-01-10"))
    g = pd.concat([mk(30, t=t) for t in days])
    sched = s.p4(days, g)
    assert list(sched) == [pd.Timestamp("2023-12-18"), pd.Timestamp("2024-01-01"), pd.Timestamp("2025-01-06")]


def test_benchmarks():
    days = s.rebalance_days(T0, T0 + pd.Timedelta(days=21))
    assert len(days) == 4 and days[1] - days[0] == pd.Timedelta(days=7)
    assert list(s.b1(days)) == [T0]
    assert all(w["bitcoin"] == 0.6 and w["ethereum"] == 0.4 for w in s.b2(days).values())
    assert list(s.pick_counts(s.b2(days))) == [2] * 4


def test_c2_is_reproducible_by_seed_and_differs_across_seeds():
    days = [T0, T0 + pd.Timedelta(days=7)]
    g = pd.concat([mk(60, t=t) for t in days])
    a, b, c = s.c2(days, g, 1), s.c2(days, g, 1), s.c2(days, g, 2)
    assert all(a[t].equals(b[t]) for t in days)
    assert any(set(a[t].index) != set(c[t].index) for t in days)
    assert all(len(a[t]) == 25 for t in days)


def test_picks_use_day_t_grades_only():
    t1 = T0 + pd.Timedelta(days=7)
    g = pd.concat([mk(40, t=T0), mk(40, t=t1)])
    base = s.p1([T0, t1], g)[T0]
    g2 = g.copy()
    g2.loc[g2["date"] == t1, "grade"] = g2.loc[g2["date"] == t1, "grade"].iloc[::-1].values
    assert s.p1([T0, t1], g2)[T0].equals(base)
