from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from signals import research
from signals.research import Config, bar, chain, pick_for_year, shorts_ship, walk_forward

A = Config("A", "R", 2.0, None, "long")
B = Config("B", "S", 3.0, 50.0, "long_short")
C = Config("C", "B", 1.5, None, "long")


def _grid(sharpes: dict) -> pd.DataFrame:
    """sharpes: {(config, period): sharpe}, at funding 0.10."""
    rows = []
    for (cfg, period), sh in sharpes.items():
        rows.append({**research._cfg_cols(cfg), "funding": 0.10, "period": period, "sharpe": sh})
    return pd.DataFrame(rows)


def _full_grid(train: dict, later: dict) -> pd.DataFrame:
    """train[y] = {cfg: sharpe over 2014..y-1}; later = same sharpe put on every period that ends >= y."""
    s = {}
    for cfg in (A, B, C):
        for y in research.TEST_YEARS:
            s[(cfg, research.train_period(y))] = train[y][cfg]
        for p, *_ in research.periods():
            if not p.startswith("2014-") or p == "2014-2025":
                s[(cfg, p)] = later[cfg]
    return _grid(s)


def test_walk_forward_picks_use_only_prior_years():
    train = {y: {A: 1.0, B: 0.5, C: 0.2} for y in research.TEST_YEARS}
    train[2021] = {A: 0.1, B: 0.9, C: 0.2}
    g = _full_grid(train, {A: 0.0, B: 0.0, C: 0.0})
    assert pick_for_year(g, 2020, long_only=False) == A
    assert pick_for_year(g, 2021, long_only=False) == B
    assert pick_for_year(g, 2021, long_only=True) == C  # B is long_short
    # making C great in every period that touches Y or later changes no pick
    g2 = _full_grid(train, {A: 0.0, B: 0.0, C: 9.0})
    for y in research.TEST_YEARS:
        assert pick_for_year(g2, y, False) == pick_for_year(g, y, False)
    # the training window for Y ends on 31 Dec of Y-1
    for label, a, b in research.periods():
        if label.startswith("2014-") and label != "2014-2025":
            y = int(label[5:]) + 1
            assert b == pd.Timestamp(f"{y - 1}-12-31")


def test_period_rows_train_window_ignores_later_returns():
    idx = pd.date_range("2014-01-01", "2025-11-30", freq="D")
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0.001, 0.02, len(idx)), index=idx)

    def rows(ret):
        eq = pd.DataFrame({"ret": ret, "turnover": 0.0, "equity": 100 * (1 + ret).cumprod()})
        trades = pd.DataFrame({"entry_date": pd.to_datetime([]), "side": []})
        res = research.Result(eq, trades, pd.DataFrame(), A)
        return pd.DataFrame(research.period_rows(A, 0.1, res)).set_index("period")["sharpe"]

    r2 = r.copy()
    r2.loc["2020-01-01":] = rng.normal(0.01, 0.02, len(r2.loc["2020-01-01":]))
    a, b = rows(r), rows(r2)
    assert a["2014-2019"] == b["2014-2019"]
    assert a["2014-2020"] != b["2014-2020"]


def _year_returns(year_means: dict, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    parts = []
    for y, m in year_means.items():
        idx = pd.date_range(f"{y}-01-01", f"{y}-12-31" if y < 2025 else "2025-11-30", freq="D")
        parts.append(pd.Series(m + rng.normal(0, 0.01, len(idx)), index=idx))
    r = pd.concat(parts)
    return pd.DataFrame({"ret": r, "turnover": 0.0, "equity": 100 * (1 + r).cumprod()})


def test_bar_counts_6_of_8():
    years = research.TEST_YEARS
    randoms = [_year_returns({y: 0.0 for y in years}, seed=s) for s in range(5)]
    btc = _year_returns({y: -0.001 for y in years}, seed=99) * 1
    btc["ret"] = btc["ret"] * 5  # high vol, so a larger drawdown

    six = _year_returns({y: (0.005 if i < 6 else -0.005) for i, y in enumerate(years)}, seed=7)
    out = bar(six, randoms, btc)
    assert out["test1"]["n_years"] == 6 and out["test1"]["pass"]
    assert out["test1"]["years_passed"] == years[:6]

    five = _year_returns({y: (0.005 if i < 5 else -0.005) for i, y in enumerate(years)}, seed=7)
    out5 = bar(five, randoms, btc)
    assert out5["test1"]["n_years"] == 5 and not out5["test1"]["pass"]
    assert out5["verdict"] == "no"


def test_bar_yes_needs_all_three():
    years = research.TEST_YEARS
    randoms = [_year_returns({y: 0.0 for y in years}, seed=s) for s in range(5)]
    book = _year_returns({y: 0.004 for y in years}, seed=7)
    weak_btc = _year_returns({y: -0.002 for y in years}, seed=9)
    assert bar(book, randoms, weak_btc)["verdict"] == "yes"
    strong_btc = _year_returns({y: 0.02 for y in years}, seed=9)
    out = bar(book, randoms, strong_btc)
    assert out["test1"]["pass"] and not out["test2"]["pass"] and out["verdict"] == "no"


def test_shorts_ship_only_if_long_short_beats_long_only():
    years = research.TEST_YEARS
    lo = _year_returns({y: 0.002 for y in years}, seed=1)
    better = _year_returns({y: 0.004 for y in years}, seed=2)
    worse = _year_returns({y: 0.0 for y in years}, seed=3)
    assert shorts_ship(lo, better)["ship"]
    assert not shorts_ship(lo, worse)["ship"]
    assert not shorts_ship(lo, lo)["ship"]  # a tie does not ship


def test_chain_takes_each_year_from_its_pick():
    years = research.TEST_YEARS
    fa = _year_returns({y: 0.001 for y in years}, seed=1)
    fc = _year_returns({y: -0.001 for y in years}, seed=2)
    picks = {y: (A if y % 2 else C) for y in years}
    eq = chain(picks, {A.name: fa, C.name: fc})
    for y in years:
        src = fa if y % 2 else fc
        pd.testing.assert_series_equal(eq.loc[str(y), "ret"], src.loc[str(y), "ret"])
    assert eq["equity"].iloc[-1] == pytest.approx(100 * np.prod(1 + eq["ret"]))


def test_walk_forward_book_uses_pick_runs():
    years = research.TEST_YEARS
    train = {y: {A: 1.0, B: 0.5, C: 0.2} for y in years}
    train[2022] = {A: 0.1, B: 0.2, C: 0.9}
    g = _full_grid(train, {A: 0.0, B: 0.0, C: 0.0})
    runs = {}
    for i, cfg in enumerate((A, B, C)):
        eq = _year_returns({y: 0.001 * i for y in years}, seed=i)
        tr = pd.DataFrame({"slug": ["x"], "side": ["long"], "entry_date": [pd.Timestamp("2022-03-01")],
                           "pnl": [1.0]})
        oc = pd.DataFrame({"long": 0, "short": 0}, index=eq.index)
        runs[(cfg.name, 0.10)] = research.Result(eq, tr, oc, cfg)
    picks, book = walk_forward(g, runs)
    assert picks[2022] == C and picks[2021] == A
    pd.testing.assert_series_equal(book.equity.loc["2022", "ret"], runs[(C.name, 0.1)].equity.loc["2022", "ret"])
    assert list(book.trades["config"]) == [C.name]


REAL = Path("data/portfolio/panel_fixed_0.5.parquet")


@pytest.mark.skipif(not REAL.exists(), reason="sealed data not present")
def test_research_never_reads_past_seal(tmp_path, monkeypatch):
    calls = []
    real_load = research.load

    def spy(*a, **k):
        calls.append(k.get("unseal", a[0] if a else False))
        return real_load(*a, **k)

    monkeypatch.setattr(research, "load", spy)
    cfgs = [Config("C", "B", 2.0, None, "long"), Config("A", "R", 3.0, None, "long_short")]
    research.main(tmp_path, configs=cfgs, seeds=range(2), workers=1)
    assert calls and not any(calls)
    seal = research.SEAL_DATE
    for f in tmp_path.iterdir():
        text = f.read_text()
        dates = pd.to_datetime(pd.Series(__import__("re").findall(r"\d{4}-\d{2}-\d{2}", text)), errors="coerce")
        assert (dates.dropna() <= seal).all(), f.name
    trades = pd.read_csv(tmp_path / "trades.csv", parse_dates=["entry_date", "exit_date"])
    assert trades["entry_date"].max() <= seal and trades["exit_date"].max() <= seal
    assert (tmp_path / "verdict.md").read_text().startswith("# Trading signals research")
    assert "Do the signals pass the bar on 2018–2025:" in (tmp_path / "verdict.md").read_text()
