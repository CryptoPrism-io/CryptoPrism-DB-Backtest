"""The weekly analysis loop: band, drift flag, report, slippage, rolling seal, and the read-only invariants."""
import ast
import builtins
import json
import math
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from production import band as bandmod
from production import reresearch as rr
from production import weekly
from production.weekly import Record, drift_flags, last_week, render, slippage, week_label, week_stats
from signals import research
from signals.sim import Config

D = pd.Timestamp
BAND = {
    "weekly_return": {"p5": -0.04, "p50": 0.0, "p95": 0.055, "n_weeks": 413, "share_zero": 0.42},
    "drawdown_4w": {"p5": -0.10, "p50": -0.02, "worst": -0.14, "n_windows": 410},
    "research_trades": {"n": 476, "win_rate": 0.378, "avg_r": 0.367, "sd_r": 2.12},
}
LIVE = D("2026-12-05")
MON, SUN = D("2026-11-30"), D("2026-12-06")
LOOP_MODULES = [Path("production/weekly.py"), Path("production/band.py"), Path("production/reresearch.py")]
WORKFLOW = Path(".github/workflows/signals-weekly.yml")


# band ------------------------------------------------------------------------------------------

def test_weekly_returns_compound_monday_to_sunday():
    idx = pd.date_range("2024-01-01", periods=14)  # a Monday, two full weeks
    ret = pd.Series(0.01, index=idx)
    ret.iloc[7:] = -0.02
    w = bandmod.weekly_returns(ret)
    assert list(w.index) == [D("2024-01-07"), D("2024-01-14")]
    assert w.iloc[0] == pytest.approx(1.01 ** 7 - 1)
    assert w.iloc[1] == pytest.approx(0.98 ** 7 - 1)


def test_window_drawdown_and_rolling_drawdowns():
    assert bandmod.window_drawdown([100, 110, 88, 120]) == pytest.approx(88 / 110 - 1)
    assert bandmod.window_drawdown([100, 101, 102]) == 0.0
    idx = pd.date_range("2024-01-07", periods=57)  # a Sunday, then 8 weeks
    eq = pd.Series(100.0, index=idx)
    eq.loc["2024-02-01"] = 80.0  # one bad day, inside the windows ending 4 Feb .. 25 Feb
    dd = bandmod.rolling_drawdowns(eq)
    assert dd.index[0] == D("2024-02-04")  # the first Sunday with 4 weeks behind it
    assert dd.loc["2024-02-04"] == pytest.approx(-0.2)
    assert dd.loc["2024-02-25"] == pytest.approx(-0.2)
    assert dd.loc["2024-03-03"] == 0.0  # the bad day left the window (base is 4 Feb)


def test_band_from_book_percentiles():
    rng = np.random.default_rng(1)
    idx = pd.date_range("2018-01-01", "2025-11-30")
    ret = pd.Series(rng.normal(0.0005, 0.01, len(idx)), index=idx)
    b = bandmod.band_from_book(ret)
    weeks = bandmod.weekly_returns(ret)
    assert b["weekly_return"]["p5"] == pytest.approx(np.percentile(weeks, 5))
    assert b["weekly_return"]["p95"] == pytest.approx(np.percentile(weeks, 95))
    assert b["weekly_return"]["n_weeks"] == len(weeks) == 413
    assert b["drawdown_4w"]["p5"] < b["drawdown_4w"]["p50"] <= 0
    assert b["first_week_end"] == "2018-01-07" and b["last_week_end"] == "2025-11-30"


def test_trade_stats_count_wins_on_net_pnl():
    t = pd.DataFrame({"pnl": [1.0, -0.5, 0.0, 2.0], "r_multiple": [1.0, -1.0, 0.1, 2.0]})
    s = bandmod.trade_stats(t)
    assert s["n"] == 4 and s["win_rate"] == 0.5 and s["avg_r"] == pytest.approx(0.525)
    assert s["sd_r"] == pytest.approx(np.std([1.0, -1.0, 0.1, 2.0], ddof=1))


def test_committed_band_matches_research_numbers():
    b = json.loads(bandmod.BAND_PATH.read_text())
    assert b["weekly_return"]["p5"] < 0 < b["weekly_return"]["p95"]
    assert b["drawdown_4w"]["p5"] < 0
    stats = pd.read_csv("reports/signals/research/entry_stats.csv")
    row = stats[(stats["source"] == "picks") & (stats["side"] == "long")].iloc[0]
    assert b["research_trades"]["win_rate"] == pytest.approx(row["win_rate"])
    assert b["research_trades"]["avg_r"] == pytest.approx(row["avg_r"])
    assert b["research_trades"]["n"] == row["trades"]
    year_table = pd.read_csv("reports/signals/research/year_table.csv").set_index("year")
    for y, sh in b["yearly_sharpe_check"].items():
        want = year_table.loc[int(y), "long_only_sharpe"]
        assert (sh is None and np.isnan(want)) or sh == pytest.approx(want, abs=1e-9)
    assert "walk-forward" in b["how"].lower()


# drift -----------------------------------------------------------------------------------------

def _s(**kw):
    s = {"week_return": 0.0, "drawdown_4w": -0.01, "closed_to_date": 0, "hit_rate": None, "avg_r": None}
    s.update(kw)
    return s


def test_drift_none_inside_band():
    assert drift_flags(_s(), BAND) == []
    assert drift_flags(_s(week_return=0.05, drawdown_4w=-0.09), BAND) == []
    assert drift_flags(_s(week_return=None, drawdown_4w=None), BAND) == []  # not live yet


def test_drift_on_return_and_drawdown():
    assert "weekly return" in drift_flags(_s(week_return=0.06), BAND)[0]
    assert "weekly return" in drift_flags(_s(week_return=-0.041), BAND)[0]
    assert "4-week drawdown" in drift_flags(_s(drawdown_4w=-0.11), BAND)[0]


def test_drift_on_hit_rate_and_r_needs_twenty_trades():
    # far off, but only 19 closed trades: no test yet
    assert drift_flags(_s(closed_to_date=19, hit_rate=0.0, avg_r=-1.0), BAND) == []
    flags = drift_flags(_s(closed_to_date=20, hit_rate=0.0, avg_r=-1.0), BAND)
    assert len(flags) == 2 and "hit rate" in flags[0] and "average R" in flags[1]
    # the 90% interval at n = 100: p0 +/- 1.645 sqrt(p0 (1-p0) / n)
    h = 1.6448536269514722 * math.sqrt(0.378 * 0.622 / 100)
    assert weekly.hit_interval(BAND, 100) == pytest.approx((0.378 - h, 0.378 + h))
    assert drift_flags(_s(closed_to_date=100, hit_rate=0.378 + 0.99 * h, avg_r=0.367), BAND) == []
    assert drift_flags(_s(closed_to_date=100, hit_rate=0.378 + 1.01 * h, avg_r=0.367), BAND) != []
    r = 1.6448536269514722 * 2.12 / 10
    assert drift_flags(_s(closed_to_date=100, hit_rate=0.378, avg_r=0.367 - 1.01 * r), BAND) != []
    assert drift_flags(_s(closed_to_date=100, hit_rate=0.378, avg_r=0.367 - 0.99 * r), BAND) == []


# week, slippage, rendering ---------------------------------------------------------------------

def test_last_week_and_label():
    assert last_week("2026-12-07") == (MON, SUN)  # a Monday: the week just ended
    assert last_week("2026-12-09") == (MON, SUN)
    assert last_week("2026-12-06") == (D("2026-11-23"), D("2026-11-29"))  # Sunday's week is not complete
    assert week_label(MON) == "2026-49"
    assert week_label(D("2026-12-28")) == "2026-53"


def _market(days, window=False, stale=None):
    stale = stale or {}
    return pd.DataFrame({"date": days, "mode": "bull" if window else "bear", "window_open": window,
                         "n_breakouts": int(window), "rules_version": "A-B-k3-f50-L@abc1234",
                         "stale_held": [stale.get(d, "") for d in days]})


def _equity(days, values, btc):
    eq = pd.Series(values, index=days, dtype=float)
    return pd.DataFrame({"date": days, "equity": eq.to_numpy(), "btc_equity": btc,
                         "drawdown": (eq / eq.cummax() - 1).to_numpy(), "open_trades": 0})


EMPTY_TRADES = pd.DataFrame({c: pd.Series(dtype="datetime64[ns]" if c in ("entry_date", "exit_date") else float)
                             for c in ["trade_id", "slug", "entry_date", "entry_px", "stop0", "exit_date", "exit_px",
                                       "reason", "r_multiple", "pnl", "status"]})
EMPTY_WATCH = pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "slug": pd.Series(dtype=object),
                            "ref_price": pd.Series(dtype=float)})


def test_slippage_against_the_signal_close():
    trades = pd.DataFrame({"trade_id": ["aaa:2026-12-10", "bbb:2026-12-11"], "slug": ["aaa", "bbb"],
                           "entry_date": [D("2026-12-10"), D("2026-12-11")], "entry_px": [105.0, 9.0]})
    watch = pd.DataFrame({"date": [D("2026-12-09"), D("2026-12-11")], "slug": ["aaa", "bbb"], "ref_price": [100.0, 10.0]})
    out = slippage(trades, watch).set_index("slug")
    assert out.loc["aaa", "slippage"] == pytest.approx(0.05)
    assert np.isnan(out.loc["bbb", "slippage"])  # no watchlist row the day before entry


def test_report_with_no_trades_renders_cleanly():
    days = pd.date_range(LIVE, SUN)
    rec = Record(LIVE, _market(days), EMPTY_WATCH, EMPTY_TRADES, _equity(days, [100.0, 100.0], [100.0, 98.0]))
    s = week_stats(rec, MON, SUN, BAND)
    assert s["week_return"] == 0.0 and s["btc_return"] == pytest.approx(-0.02) and s["partial"]
    assert s["drift"] == [] and s["window_days"] == 0 and s["market_days"] == 2
    md = render(s, BAND, "2026-49")
    assert md.startswith("# Weekly signals report 2026-49")
    assert "**Drift flag: none**" in md
    assert "No trades yet." in md and "No closed trades yet." in md and "No entries yet." in md
    assert "Entry window open: 0 of 2 days." in md
    assert "inside this week" in md
    assert "nan" not in md.lower()
    assert "no trades yet" in weekly.pr_body(s, "2026-49", Path("reports/signals/live/weekly-2026-49.md"))


def test_report_before_the_record_starts():
    rec = Record(None, _market(pd.DatetimeIndex([])), EMPTY_WATCH, EMPTY_TRADES,
                 pd.DataFrame(columns=["date", "equity", "btc_equity", "drawdown", "open_trades"]))
    s = week_stats(rec, MON, SUN, BAND)
    md = render(s, BAND, "2026-49")
    assert "no rows for this week" in md and "**Drift flag: none**" in md


def _with_trades():
    days = pd.date_range("2026-12-01", "2026-12-27")
    vals = np.linspace(100, 104, len(days))
    vals[-3:] = [93.0, 92.0, 94.0]  # a fall inside the last week
    eq = _equity(days, vals, np.linspace(100, 101, len(days)))
    trades = pd.DataFrame({
        "trade_id": ["aaa:2026-12-15", "bbb:2026-12-22", "ccc:2026-12-23"], "slug": ["aaa", "bbb", "ccc"],
        "entry_date": [D("2026-12-15"), D("2026-12-22"), D("2026-12-23")], "entry_px": [10.2, 51.0, 2.0],
        "stop0": [9.0, 45.0, 1.7], "exit_date": [D("2026-12-24"), pd.NaT, D("2026-12-26")],
        "exit_px": [12.0, np.nan, 1.8], "reason": ["trail", "open", "stop"], "r_multiple": [1.5, np.nan, -0.67],
        "pnl": [1.4, np.nan, -0.7], "status": ["closed", "open", "closed"]})
    watch = pd.DataFrame({"date": [D("2026-12-14"), D("2026-12-21"), D("2026-12-22")], "slug": ["aaa", "bbb", "ccc"],
                          "ref_price": [10.0, 50.0, 2.0]})
    mk = _market(days, window=True, stale={D("2026-12-25"): "bbb"})
    return Record(D("2026-12-01"), mk, watch, trades, eq)


def test_report_with_trades():
    rec = _with_trades()
    mon, sun = last_week("2026-12-28")
    s = week_stats(rec, mon, sun, BAND)
    eq = rec.equity.set_index("date")["equity"]
    assert s["week_return"] == pytest.approx(eq.loc["2026-12-27"] / eq.loc["2026-12-20"] - 1)
    assert not s["partial"]
    assert len(s["opened"]) == 2 and len(s["closed"]) == 2 and s["open_now"] == 1
    assert s["closed_to_date"] == 2 and s["hit_rate"] == 0.5 and s["avg_r"] == pytest.approx((1.5 - 0.67) / 2)
    assert s["drawdown_4w"] == pytest.approx(92.0 / eq.loc[:"2026-12-24"].max() - 1)
    assert s["stale_days"] == 1 and s["stale_coins"] == ["bbb"] and s["window_days"] == 7
    assert any("weekly return" in d for d in s["drift"])  # about -9%: below the band
    md = render(s, BAND, week_label(mon), research_note="No change proposed.")
    assert "**Drift flag: YES**" in md
    assert "| bbb:2026-12-22 | 2026-12-22 | 51 | 45 | open |" in md
    assert "| ccc:2026-12-23 | 2026-12-23 | 2026-12-26 | 1.8 | stop | -0.67 | -0.70 |" in md
    assert "| bbb:2026-12-22 | 50 | 51 | +2.00% |" in md
    assert "Average slippage since launch: +1.33%." in md  # (+2% + 2% + 0%) / 3
    assert "starts at 20 closed trades (2 so far)" in md
    assert "## Monthly re-research" in md and "stale_held): 1 (bbb)." in md
    body = weekly.pr_body(s, week_label(mon), Path("x.md"))
    assert "**Drift flag:** YES" in body


# rolling seal ----------------------------------------------------------------------------------

def test_rolling_seal_dates():
    s = rr.rolling_seal("2026-12-07")
    assert (s["seal"], s["forward_start"], s["forward_end"]) == (D("2025-11-30"), D("2025-12-01"), D("2026-11-30"))
    s = rr.rolling_seal("2027-01-04")
    assert (s["seal"], s["forward_start"], s["forward_end"]) == (D("2025-12-31"), D("2026-01-01"), D("2026-12-31"))
    s = rr.rolling_seal("2028-03-06")  # leap year
    assert (s["seal"], s["forward_end"]) == (D("2027-02-28"), D("2028-02-29"))
    for today in pd.date_range("2026-12-01", "2028-12-31", freq="7D"):
        s = rr.rolling_seal(today)
        assert (s["forward_end"].to_period("M") - s["forward_start"].to_period("M")).n == 11
        assert s["forward_end"] < today and s["seal"] + pd.Timedelta(days=1) == s["forward_start"]


def test_window_for_the_rolled_seal():
    w = rr.window_for(D("2025-11-30"))
    assert w == research.DEFAULT  # December 2026's window is the original research window
    assert [p for p in research.periods(w)] == research.periods()
    w = rr.window_for(D("2026-06-30"))
    assert w.test_years == tuple(range(2018, 2027)) and w.whole == "2014-2026"
    labels = [p[0] for p in research.periods(w)]
    assert "2014-2025" in labels and "2018-2026" in labels and labels.count("2026") == 1
    assert rr.window_for(D("2027-02-28")).test_years[-1] == 2026  # two months of 2027 are not a test year


def test_rolled_bar_compares_book_and_btc_over_the_same_dates():
    # a February run: the seal's year has two months, so it is not a test year and the book stops on 31 Dec
    w = rr.window_for(D("2027-02-28"))
    assert w.end == D("2027-02-28") and w.test_years[-1] == 2026
    assert rr.tested_end(w) == D("2026-12-31")
    idx = pd.date_range("2017-12-01", w.end)
    close = pd.DataFrame({"bitcoin": np.linspace(10000, 50000, len(idx))}, index=idx)
    inp = type("Inp", (), {"close_c": close})()
    cfg = Config("A", "B", 3.0, 50.0, "long")
    run = pd.DataFrame({"ret": 0.001, "turnover": 0.0}, index=idx)
    book = research.chain({y: cfg for y in w.test_years}, {cfg.name: run})
    btc = research.btc_equity(inp, w.test_years[0], rr.tested_end(w))
    assert btc.index.min() == book.index.min() == D("2018-01-01")
    assert btc.index.max() == book.index.max() == D("2026-12-31")
    assert len(btc) == len(book)
    # a window that ends inside its last test year is cut at the seal
    assert rr.tested_end(rr.window_for(D("2026-06-30"))) == D("2026-06-30")


def test_first_monday():
    assert rr.is_first_monday("2026-12-07") and rr.is_first_monday("2027-02-01")
    assert not rr.is_first_monday("2026-12-14") and not rr.is_first_monday("2026-12-06")


def test_default_research_periods_unchanged():
    labels = [p[0] for p in research.periods()]
    assert labels[:12] == [str(y) for y in range(2014, 2026)]
    assert labels[12:] == [f"2014-{y}" for y in range(2017, 2025)] + ["2014-2025", "2018-2025"]
    assert research.periods()[-1] == ("2018-2025", D("2018-01-01"), D("2025-11-30"))


# read-only and no-rule-write invariants ---------------------------------------------------------

SQL_WRITE = re.compile(r"\b(INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|TRUNCATE|GRANT|COPY|LOCK)\b", re.I)
FORBIDDEN_NAMES = {"upsert", "apply_schema", "to_sql", "exec_driver_sql", "begin", "write_verdict",
                   "FROZEN_RULES", "engine_from_url"}


@pytest.mark.parametrize("path", LOOP_MODULES, ids=lambda p: p.name)
def test_loop_has_no_write_path_to_the_db_or_the_rules(path):
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert "frozen_rules.json" not in node.value, f"{path}: names the frozen rules file"
            if node.value.lstrip().upper().startswith("SELECT"):
                assert not SQL_WRITE.search(node.value), f"{path}: {node.value}"
        if isinstance(node, ast.Attribute):
            assert node.attr not in FORBIDDEN_NAMES, f"{path}: uses .{node.attr}"
            # research.main writes frozen_rules.json; the loop only calls its pieces
            if isinstance(node.value, ast.Name) and node.value.id == "research":
                assert node.attr != "main", f"{path}: calls research.main"
        if isinstance(node, ast.Name):
            assert node.id not in FORBIDDEN_NAMES, f"{path}: uses {node.id}"
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith(("production.db", "signals.research")):
            assert not {a.name for a in node.names} & (FORBIDDEN_NAMES | {"main"}), f"{path}: imports a writer"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "engine_from_env":
            ro = [k for k in node.keywords if k.arg == "read_only"]
            assert ro and isinstance(ro[0].value, ast.Constant) and ro[0].value.value is True, \
                f"{path}: engine_from_env without read_only=True"
    # every SQL statement the weekly report sends is a SELECT
    if path.name == "weekly.py":
        for sql in weekly.SELECTS.values():
            assert sql.startswith("SELECT ") and not SQL_WRITE.search(sql)


def test_workflow_never_pushes_main_or_runs_the_writer():
    text = WORKFLOW.read_text()
    perms = re.search(r"^permissions:\n((?:  .+\n)+)", text, re.M).group(1)
    assert sorted(l.strip() for l in perms.splitlines()) == ["contents: write", "pull-requests: write"]
    assert text.count("permissions:") == 1  # no job widens it
    pushes = [l.strip() for l in text.splitlines() if "git push" in l]
    assert pushes and all(re.search(r'"HEAD:refs/heads/\$branch"$', p) for p in pushes)
    assert re.findall(r'branch="([^"]+)"', text) == ["research/$MONTH", "weekly/$WEEK"]
    assert "production.run" not in text and "production.weekly" in text and "production.reresearch" in text
    assert 'cron: "0 5 * * 1"' in text and "workflow_dispatch" in text
    assert "--base main" in text and "gh pr merge" not in text


def _tiny_inputs():
    from portfolio.data import daily_grades
    from production.daily import first_seen, normalize, prism_ranks
    from signals.data import inputs_from_ohlcv
    from signals.features import features
    from tests.production.test_production_daily import market

    ohlcv = normalize(market())
    seal = D("2024-05-31")
    inp, feat = rr.build_inputs(ohlcv, seal)
    return ohlcv, seal, inp, feat


def test_build_inputs_stops_at_the_seal():
    ohlcv, seal, inp, _ = _tiny_inputs()
    assert ohlcv["date"].max() > seal
    for name in ("open", "close", "close_c", "universe", "raw_jump"):
        assert getattr(inp, name).index.max() <= seal
    assert inp.grades["date"].max() <= seal


def test_rerun_writes_only_its_evidence(tmp_path, monkeypatch):
    _, seal, inp, feat = _tiny_inputs()
    rules = Path("reports/signals/research/frozen_rules.json")
    before = rules.read_bytes()
    written = []
    real_write_text, real_open, real_to_csv = Path.write_text, builtins.open, pd.DataFrame.to_csv

    def spy_write_text(self, *a, **k):
        written.append(Path(self))
        return real_write_text(self, *a, **k)

    def spy_open(file, mode="r", *a, **k):
        if any(c in mode for c in "wax+"):
            written.append(Path(file))
        return real_open(file, mode, *a, **k)

    def spy_to_csv(self, path=None, *a, **k):
        if path is not None:
            written.append(Path(path))
        return real_to_csv(self, path, *a, **k)

    monkeypatch.setattr(Path, "write_text", spy_write_text)
    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(pd.DataFrame, "to_csv", spy_to_csv)
    monkeypatch.setattr(pd.DataFrame, "to_parquet", lambda *a, **k: pytest.fail("the loop wrote a parquet"))

    w = research.Window(D("2023-01-01"), seal, (2024,))
    frozen = Config("A", "B", 3.0, 50.0, "long")
    cfgs = [frozen, Config("C", "B", 2.0, None, "long")]
    btc_calls = []
    real_btc = research.btc_equity

    def spy_btc(inp_, start, end):
        btc_calls.append((start, end))
        return real_btc(inp_, start, end)

    monkeypatch.setattr(research, "btc_equity", spy_btc)
    s, grid = rr.rerun(inp, feat, w, frozen, configs=cfgs, seeds=range(2))
    assert btc_calls == [(2024, rr.tested_end(w))]
    assert written == []  # rerun itself writes nothing
    assert s["window"]["end"] == "2024-05-31" and s["candidate"] in {c.name for c in cfgs}
    assert set(grid["period"]) >= {"2023-2024", "2023-2023", "2024-2024"}
    out = tmp_path / "research-2024-06"
    paths = rr.write_evidence(out, s, grid, "2024-06")
    assert written and all(out in p.parents for p in written)
    assert not any(p.name == "frozen_rules.json" for p in written)
    assert sorted(p.name for p in paths) == ["evidence.md", "grid.csv", "note.md", "summary.json"]
    with pytest.raises(ValueError, match="research folder"):
        rr.write_evidence(research.OUT_DIR, s, grid, "2024-06")
    with pytest.raises(ValueError, match="research folder"):
        rr.write_evidence(research.OUT_DIR / "sub", s, grid, "2024-06")
    assert rules.read_bytes() == before
    assert "Monthly re-research 2024-06" in (out / "evidence.md").read_text()


def test_proposal_rule():
    frozen = Config("A", "B", 3.0, 50.0, "long")
    assert rr.long_configs() and all(c.book == "long" for c in rr.long_configs())
    assert len(rr.long_configs()) == 90 and frozen in rr.long_configs()


# against a real Postgres -----------------------------------------------------------------------

PG = os.getenv("PG_TEST_URL")
SCHEMA = "signals_weekly_test"


@pytest.fixture
def pg():
    sa = pytest.importorskip("sqlalchemy")
    pytest.importorskip("psycopg2")
    from production import db

    admin = sa.create_engine(PG)
    with admin.begin() as c:
        c.exec_driver_sql(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA}")
    rw = sa.create_engine(PG, connect_args={"options": f"-c search_path={SCHEMA} -c timezone=UTC"})
    db.apply_schema(rw)
    rec = _with_trades()
    with rw.begin() as c:
        c.exec_driver_sql("INSERT INTO signals_meta (key, value) VALUES ('live_start', '2026-12-01')")
    rec.market.assign(n_breakouts=1, btc_close=1.0, btc_ma200=1.0, coverage=1.0).to_sql(
        "signals_market", rw, if_exists="append", index=False)
    rec.watchlist.to_sql("signals_watchlist", rw, if_exists="append", index=False)
    rec.trades.to_sql("signals_trades", rw, if_exists="append", index=False)
    rec.equity.to_sql("signals_equity", rw, if_exists="append", index=False)
    ro = sa.create_engine(PG, connect_args={
        "options": f"-c search_path={SCHEMA} " + db.READ_ONLY_SESSION["options"]})
    yield rw, ro, rec
    ro.dispose()
    rw.dispose()
    with admin.begin() as c:
        c.exec_driver_sql(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
    admin.dispose()


def _snapshot(engine):
    with engine.connect() as c:
        return {t: pd.read_sql(f"SELECT * FROM {t} ORDER BY 1", c).to_csv() for t in weekly.LIVE_TABLES}


@pytest.mark.skipif(not PG, reason="PG_TEST_URL is not set (CI runs a postgres:16 service)")
def test_weekly_reads_the_db_read_only(pg, tmp_path, monkeypatch):
    import sqlalchemy as sa
    from production import db

    rw, ro, rec = pg
    with ro.connect() as c, pytest.raises(sa.exc.InternalError, match="read-only transaction"):
        c.execute(sa.text("INSERT INTO signals_meta (key, value) VALUES ('x', 'y')"))
    before = _snapshot(rw)
    got = weekly.read_record(ro)
    assert got.live_start == D("2026-12-01") and len(got.trades) == 3 and len(got.equity) == len(rec.equity)
    calls = []

    def fake_engine(read_only=False):
        calls.append(read_only)
        return ro

    monkeypatch.setattr(db, "engine_from_env", fake_engine)
    assert weekly.main(["--today", "2026-12-28", "--out-dir", str(tmp_path), "--pr-body", str(tmp_path / "b.md")]) == 0
    assert calls == [True]
    md = (tmp_path / "weekly-2026-52.md").read_text()
    assert "| ccc:2026-12-23 | 2026-12-23 | 2026-12-26 | 1.8 | stop | -0.67 | -0.70 |" in md
    assert _snapshot(rw) == before


@pytest.mark.skipif(not PG, reason="PG_TEST_URL is not set (CI runs a postgres:16 service)")
def test_weekly_with_no_tables_yet(pg):
    import sqlalchemy as sa

    _, ro, _ = pg
    empty = sa.create_engine(PG, connect_args={"options": "-c search_path=no_such_schema -c timezone=UTC"})
    rec = weekly.read_record(empty)
    empty.dispose()
    assert rec.live_start is None and rec.trades.empty
    md = render(week_stats(rec, MON, SUN, BAND), BAND, "2026-49")
    assert "No trades yet." in md
