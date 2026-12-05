import numpy as np
import pandas as pd

from portfolio.metrics import bar, c2_rank, metrics, year_table


def frame(values, start="2020-01-01"):
    idx = pd.date_range(start, periods=len(values), freq="D")
    eq = pd.Series(values, index=idx, dtype=float)
    return pd.DataFrame({"equity": eq, "ret": eq.pct_change().fillna(0.0),
                         "turnover": 0.0, "cash": 0.0})


def test_max_drawdown_known_path():
    assert metrics(frame([100, 120, 60, 90]))["max_dd"] == -0.5


def test_longest_underwater_days():
    m = metrics(frame([100, 90, 95, 100, 99, 98, 97, 101]))
    assert m["longest_underwater_days"] == 3


def test_sharpe_of_constant_return_is_nan_not_inf():
    f = frame([100 * 1.01 ** i for i in range(30)])
    f["ret"] = 0.01
    m = metrics(f)
    assert np.isnan(m["sharpe"])


def _table(rows):
    return pd.DataFrame(rows, columns=["portfolio", "year", "max_dd", "vol", "sharpe"])


def _build(p1_good, c1_worse, p1_sharpe=1.0, b3_sharpe=0.5):
    rows, c2 = [], [f"C2_{i:03d}" for i in range(3)]
    for y in list(range(2018, 2027)) + ["all"]:
        good = y == "all" or p1_good(y)
        rows.append(["P1", y, -0.1 if good else -0.5, 0.2 if good else 0.9, p1_sharpe if y == "all" else 0])
        rows.append(["B3", y, -0.3, 0.5, b3_sharpe if y == "all" else 0])
        for n in c2:
            rows.append([n, y, -0.3, 0.5, 0])
        rows.append(["C1", y, -0.6 if (y == "all" or c1_worse(y)) else -0.05, 0.5, 0])
    return _table(rows), c2


def test_bar_yes_partly_no():
    t, c2 = _build(lambda y: True, lambda y: True)
    assert bar(t, c2)["verdict"] == "yes"
    t, c2 = _build(lambda y: y < 2024, lambda y: False)  # test1 passes (6), test2 passes, test3 fails
    r = bar(t, c2)
    assert r["verdict"] == "partly" and r["passes"] == 2
    t, c2 = _build(lambda y: y < 2023, lambda y: False, p1_sharpe=0.1)
    assert bar(t, c2)["verdict"] == "no"


def test_c2_median_comparison_uses_median_of_200():
    c2 = [f"C2_{i:03d}" for i in range(200)]
    rows = []
    for y in range(2018, 2027):
        rows.append(["P1", y, -0.2, 0.3, 0])
        rows.append(["B3", y, -0.5, 0.6, 0])
        # median max_dd = -0.3 (P1 better); mean would be dragged to ~ -0.5
        for i, n in enumerate(c2):
            rows.append([n, y, -0.3 if i < 120 else -0.9, 0.5 if i < 120 else 0.9, 0])
    t = _table(rows)
    r = bar(t, c2)
    assert r["test1"]["n_years"] == 9
    assert r["test1"]["detail"][2020]["C2_median_max_dd"] == -0.3
    rank = c2_rank(t, c2)
    assert rank[2020]["max_dd"] == 1.0 and rank[2020]["vol"] == 1.0


def test_year_table_has_all_and_partial_flag():
    res = {"P1": frame([100 + i for i in range(500)], start="2025-06-01")}
    t = year_table(res)
    assert set(t["year"].astype(str)) == {"all", "2025", "2026"}
    assert t[t["year"].astype(str) == "2026"]["partial"].all()
    assert not t[t["year"].astype(str) == "2025"]["partial"].any()


def test_first_day_loss_counts_in_drawdown_and_cagr():
    f = frame([80, 80, 80, 80, 80, 80, 80, 80])
    f["ret"] = [-0.2] + [0.0] * 7
    m = metrics(f)
    assert m["max_dd"] <= -0.2 + 1e-12
    assert m["cagr"] < 0


def test_all_cagr_equals_compounded_daily_returns():
    idx = pd.date_range("2020-01-01", "2021-12-31", freq="D")
    r = pd.Series(np.where(np.arange(len(idx)) % 2, 0.002, -0.001), index=idx)
    f = pd.DataFrame({"equity": 100 * (1 + r).cumprod(), "ret": r, "turnover": 0.0, "cash": 0.0})
    expected = (1 + r).prod() ** (365 / len(idx)) - 1
    assert abs(metrics(f)["cagr"] - expected) < 1e-12
