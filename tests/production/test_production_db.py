"""production.db against a real Postgres (CI: the postgres:16 service, PG_TEST_URL)."""
import os

import numpy as np
import pandas as pd
import pytest

if not os.getenv("PG_TEST_URL"):
    pytest.skip("PG_TEST_URL is not set: the DB tests need a Postgres (CI runs a postgres:16 service)",
                allow_module_level=True)
sa = pytest.importorskip("sqlalchemy", reason="sqlalchemy is in requirements.txt, not in .venv-prism")
pytest.importorskip("psycopg2", reason="psycopg2-binary is in requirements.txt, not in .venv-prism")

from production import daily, db, run  # noqa: E402
from production.state import StateError  # noqa: E402
from production.daily import (DMV_COLUMNS, EQUITY_COLUMNS, MARKET_COLUMNS, PRISM_COLUMNS,  # noqa: E402
                              PRISM_MARKET_COLUMNS, TRADE_COLUMNS, WATCHLIST_COLUMNS, Outputs, pick_as_of)
from tests.production.test_production_daily import AS_OF, HISTORY_DAYS, LIVE, market  # noqa: E402

SCHEMA = "signals_test"
TABLES = ["prism_scores", "signals_market", "signals_watchlist", "signals_trades", "signals_equity",
          "signals_meta", "prism_market", "dmv_reads"]
PKS = {"signals_meta": "key", "prism_scores": "date, slug", "signals_market": "date", "signals_watchlist": "date, slug",
       "signals_trades": "trade_id", "signals_equity": "date", "prism_market": "date", "dmv_reads": "date, slug"}
D = pd.Timestamp


@pytest.fixture(scope="module")
def engine():
    admin = sa.create_engine(os.environ["PG_TEST_URL"])
    with admin.begin() as c:
        c.exec_driver_sql(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA}")
    admin.dispose()
    eng = sa.create_engine(os.environ["PG_TEST_URL"],
                           connect_args={"options": f"-c search_path={SCHEMA} -c timezone=UTC"})
    yield eng
    eng.dispose()


@pytest.fixture
def fresh(engine):
    with engine.begin() as c:
        for t in TABLES:
            c.exec_driver_sql(f"DROP TABLE IF EXISTS {t}")
    db.apply_schema(engine)
    return engine


def outputs(as_of="2026-12-05", live="2026-12-01", window=True, trades=None, equity_shift=0.0):
    as_of, live = D(as_of), D(live)
    days = pd.date_range(live, as_of)
    prism = pd.DataFrame({"date": as_of, "slug": ["aaa", "bbb", "usdt"], "grade": [70.0, 55.5, np.nan],
                          "status": ["graded", "graded", "pegged"], "liquidity": [0.9, 0.5, np.nan],
                          "volatility": [0.2, 0.4, np.nan], "drawdown": [0.3, 0.1, np.nan],
                          "tail_risk": [0.5, 0.6, np.nan],
                          "why": ["Deep liquidity and mild crash days, but deep drawdowns.",
                                  "Mild crash days and deep liquidity, but deep drawdowns.", None]},
                         columns=PRISM_COLUMNS)
    mk = pd.DataFrame([{"date": as_of, "mode": "bull", "window_open": window, "n_breakouts": np.int64(window),
                        "btc_close": 95000.5, "btc_ma200": 80000.25, "rules_version": "A-B-k3-f50-L@abc1234",
                        "stale_held": "", "coverage": 0.998}], columns=MARKET_COLUMNS)
    wl = pd.DataFrame(columns=WATCHLIST_COLUMNS)
    if window:
        wl = pd.DataFrame([{"date": as_of, "slug": "aaa", "symbol": "AAA", "strength": 2.5, "ref_price": 10.0,
                            "atr14": 0.5, "stop": 8.5, "trail_rule": "Enter at the next open.",
                            "size_pct": 6.67, "grade": 70.0, "label": "label"}], columns=WATCHLIST_COLUMNS)
    if trades is None:
        trades = [("aaa", "2026-12-02", "2026-12-04", "trail"), ("bbb", "2026-12-04", None, "open")]
    tr = pd.DataFrame([{"trade_id": f"{s}:{e}", "slug": s, "entry_date": D(e),
                        "entry_px": 10.0, "stop0": 8.5, "exit_date": D(x) if x else pd.NaT,
                        "exit_px": 11.0 if x else np.nan, "reason": r, "r_multiple": 0.67 if x else np.nan,
                        "pnl": 0.5 if x else np.nan, "status": "open" if r == "open" else "closed"}
                       for s, e, x, r in trades], columns=TRADE_COLUMNS)
    eq = pd.DataFrame({"date": days, "equity": 100.0 + np.arange(len(days)) + equity_shift,
                       "btc_equity": 100.0 - np.arange(len(days)), "drawdown": 0.0,
                       "open_trades": np.ones(len(days), dtype=np.int64)}, columns=EQUITY_COLUMNS)
    pm = pd.DataFrame([{"date": as_of, "n_graded": np.int64(2), "crash_share": 0.5, "median_grade": 62.75}],
                      columns=PRISM_MARKET_COLUMNS)
    dmv = pd.DataFrame({"date": as_of, "slug": ["aaa", "bitcoin"], "trend": [80.0, 20.0],
                        "trend_quality": [35.5, 64.5], "risk_adj_return": [50.0, np.nan],
                        "direction": ["Strong uptrend", "Sideways"]}, columns=DMV_COLUMNS)
    return Outputs(prism, mk, wl, tr, eq, pm, dmv)


def state(engine):
    with engine.connect() as c:
        return {t: pd.read_sql(f"SELECT * FROM {t} ORDER BY {PKS[t]}", c) for t in TABLES}


def assert_same(a, b):
    for t in TABLES:
        pd.testing.assert_frame_equal(a[t], b[t], obj=t)


def test_schema_idempotent(fresh):
    before = state(fresh)
    db.apply_schema(fresh)
    db.apply_schema(fresh)
    assert_same(state(fresh), before)
    with fresh.connect() as c:
        cols = pd.read_sql(sa.text("SELECT column_name FROM information_schema.columns "
                                   "WHERE table_schema = :s AND table_name = 'signals_market' "
                                   "ORDER BY ordinal_position"), c, params={"s": SCHEMA})
    assert list(cols["column_name"]) == MARKET_COLUMNS


def test_upsert_twice_same_state(fresh):
    out = outputs()
    counts = db.upsert(fresh, out)
    assert state(fresh)["signals_meta"][["key", "value"]].values.tolist() == [["live_start", "2026-12-01"]]
    assert counts == {"prism_scores": 3, "signals_market": 1, "signals_watchlist": 1, "signals_trades": 2,
                      "signals_equity": 5, "prism_market": 1, "dmv_reads": 2}
    first = state(fresh)
    db.upsert(fresh, out)
    assert_same(state(fresh), first)
    s = first
    assert s["signals_market"]["window_open"].tolist() == [True]
    assert s["signals_market"]["coverage"].tolist() == [0.998]
    assert pd.isna(s["prism_scores"].set_index("slug").loc["usdt", "grade"])
    open_row = s["signals_trades"].set_index("trade_id").loc["bbb:2026-12-04"]
    assert pd.isna(open_row["exit_date"]) and open_row["status"] == "open"


def test_upsert_is_one_transaction(fresh):
    db.upsert(fresh, outputs())
    before = state(fresh)
    bad = outputs(as_of="2026-12-06", equity_shift=5.0)
    bad.trades.loc[0, "trade_id"] = None  # the 4th table violates its primary key
    with pytest.raises(sa.exc.IntegrityError):
        db.upsert(fresh, bad)
    assert_same(state(fresh), before)  # tables 1-3 and the deletes were rolled back


def test_upsert_is_one_transaction_from_empty(fresh):
    bad = outputs()
    bad.trades.loc[0, "trade_id"] = None
    with pytest.raises(sa.exc.IntegrityError):
        db.upsert(fresh, bad)
    assert all(len(v) == 0 for v in state(fresh).values())


def test_live_window_replace(fresh):
    db.upsert(fresh, outputs())
    with fresh.begin() as c:  # a row before the live window is never touched
        c.exec_driver_sql("INSERT INTO signals_equity VALUES ('2026-11-30', 99, 99, 0, 0)")
    # next day: the aaa trade is gone from the record (a revised bad print), marks change
    nxt = outputs(as_of="2026-12-06", trades=[("bbb", "2026-12-04", None, "open")], equity_shift=0.25)
    db.upsert(fresh, nxt)
    s = state(fresh)
    assert s["signals_trades"]["trade_id"].tolist() == ["bbb:2026-12-04"]
    eq = s["signals_equity"].set_index("date")["equity"]
    assert len(eq) == 7 and eq.iloc[0] == 99
    np.testing.assert_allclose(eq.iloc[1:], nxt.equity["equity"])
    assert s["signals_market"]["date"].astype(str).tolist() == ["2026-12-05", "2026-12-06"]


def test_rerun_same_day_drops_rows_it_no_longer_has(fresh):
    db.upsert(fresh, outputs())
    closed = outputs(window=False)
    closed.prism_scores = closed.prism_scores[closed.prism_scores["slug"] != "bbb"]
    db.upsert(fresh, closed)
    s = state(fresh)
    assert s["signals_watchlist"].empty
    assert s["prism_scores"]["slug"].tolist() == ["aaa", "usdt"]
    assert s["signals_market"]["window_open"].tolist() == [False]


def test_rerun_same_state(fresh):
    """prism_market, dmv_reads and prism_scores.why: written in the same transaction, rerun-identical, and a
    rerun of the day drops a read it no longer has; earlier days are kept."""
    db.upsert(fresh, outputs())
    db.upsert(fresh, outputs(as_of="2026-12-06"))
    first = state(fresh)
    db.upsert(fresh, outputs(as_of="2026-12-06"))
    assert_same(state(fresh), first)
    assert first["prism_market"]["date"].astype(str).tolist() == ["2026-12-05", "2026-12-06"]
    assert first["prism_market"]["n_graded"].tolist() == [2, 2]
    dmv = first["dmv_reads"].set_index(["date", "slug"])
    assert len(dmv) == 4 and dmv["risk_adj_return"].isna().sum() == 2
    why = first["prism_scores"].set_index("slug")["why"]
    assert why.loc["usdt"].isna().all() and why.loc["aaa"].notna().all()

    fewer = outputs(as_of="2026-12-06")
    fewer.dmv_reads = fewer.dmv_reads[fewer.dmv_reads["slug"] != "aaa"]
    db.upsert(fresh, fewer)
    s = state(fresh)
    assert s["dmv_reads"][["date", "slug"]].astype(str).values.tolist() == [
        ["2026-12-05", "aaa"], ["2026-12-05", "bitcoin"], ["2026-12-06", "bitcoin"]]

    bad = outputs(as_of="2026-12-06", equity_shift=1.0)
    bad.dmv_reads.loc[0, "slug"] = None  # the last table fails: everything before it rolls back
    with pytest.raises(sa.exc.IntegrityError):
        db.upsert(fresh, bad)
    assert_same(state(fresh), s)

    skipped = outputs(as_of="2026-12-06")
    skipped.dmv_reads = None  # a failed extra: today's rows are kept, not deleted
    db.upsert(fresh, skipped)
    assert_same(state(fresh), s)
    empty = outputs(as_of="2026-12-06")
    empty.dmv_reads = empty.dmv_reads.iloc[:0]  # an empty frame still replaces the day
    db.upsert(fresh, empty)
    assert state(fresh)["dmv_reads"]["date"].astype(str).tolist() == ["2026-12-05", "2026-12-05"]


def test_schema_adds_why_to_an_existing_prism_scores(fresh):
    with fresh.begin() as c:
        c.exec_driver_sql("DROP TABLE prism_scores")
        c.exec_driver_sql("CREATE TABLE prism_scores (date date NOT NULL, slug text NOT NULL, grade double precision, "
                          "status text NOT NULL, liquidity double precision, volatility double precision, "
                          "drawdown double precision, tail_risk double precision, PRIMARY KEY (date, slug))")
        c.exec_driver_sql("INSERT INTO prism_scores VALUES ('2026-12-04', 'aaa', 70, 'graded', 1, 1, 1, 1)")
    db.apply_schema(fresh)
    db.upsert(fresh, outputs())
    ps = state(fresh)["prism_scores"]
    assert list(ps.columns) == PRISM_COLUMNS
    assert ps["date"].astype(str).tolist() == ["2026-12-04", "2026-12-05", "2026-12-05", "2026-12-05"]
    assert pd.isna(ps["why"].iloc[0]) and ps["why"].iloc[1].startswith("Deep liquidity")
    db.apply_schema(fresh)  # the column exists now: the catalog check skips the ALTER
    assert list(state(fresh)["prism_scores"].columns) == PRISM_COLUMNS


def test_failed_extra_keeps_the_day_and_signals_still_write(fresh, monkeypatch):
    """A dmv_reads failure: the signals tables and prism_market are written and committed, today's earlier
    dmv_reads rows survive (no delete), and the run exits 1."""
    monkeypatch.setattr(daily, "MIN_COINS", 50)  # the synthetic market has 108 coins
    monkeypatch.setattr(run.db, "engine_from_env", lambda: fresh)
    load_ohlcv(fresh, market())
    assert run.main(["--as-of", "2024-06-20"]) == 0
    assert run.main(["--as-of", "2024-06-30"]) == 0
    good = state(fresh)
    assert (good["dmv_reads"]["date"].astype(str) == "2024-06-30").sum() > 50
    with fresh.begin() as c:  # lose the day's signals rows, so the failing run must write them again
        for t in ("signals_market", "signals_equity", "prism_market"):
            c.exec_driver_sql(f"DELETE FROM {t} WHERE date = '2024-06-30'")

    def boom(*args, **kwargs):
        raise KeyError("strong")
    monkeypatch.setattr(daily, "dmv_reads", boom)
    assert run.main(["--as-of", "2024-06-30"]) == 1
    assert_same(state(fresh), good)


# reads --------------------------------------------------------------------------------------------

OHLCV_DDL = """
DROP TABLE IF EXISTS "1K_coins_ohlcv";
CREATE TABLE "1K_coins_ohlcv" (id bigint, slug text, name text, symbol text, timestamp timestamptz,
    open double precision, high double precision, low double precision, close double precision,
    volume double precision, market_cap double precision);
"""


def load_ohlcv(engine, df):
    with engine.begin() as c:
        c.exec_driver_sql(OHLCV_DDL)
    df = df.assign(name=df["slug"])
    if "id" not in df:
        df = df.assign(id=np.arange(len(df)))
    df.to_sql("1K_coins_ohlcv", engine, if_exists="append", index=False, method="multi", chunksize=5000)


def test_read_ohlcv_dedupe_and_utc_days(engine):
    rows = pd.DataFrame({
        "id": [1, 2, 3, 4],
        "slug": ["aaa", "aaa", "aaa", "bbb"], "symbol": "X",
        "timestamp": pd.to_datetime(["2026-12-04 00:00Z", "2026-12-04 00:00Z", "2026-12-05 23:30-05:00",
                                     "2026-12-05 12:00Z"], utc=True),
        "open": 1.0, "high": 1.0, "low": 1.0, "close": [0.0, 2.0, 3.0, 4.0], "volume": 1.0,
        "market_cap": 1.0,
    })
    load_ohlcv(engine, rows)
    got = db.read_ohlcv(engine, "2026-12-04", "2026-12-06")
    assert list(got.columns) == ["slug", "symbol", "date", "open", "high", "low", "close", "volume",
                                 "market_cap"]
    keyed = got.set_index(["slug", "date"])["close"]
    assert keyed.to_dict() == {("aaa", D("2026-12-04")): 2.0,  # the duplicate: last by id
                               ("aaa", D("2026-12-06")): 3.0,  # 23:30 at -05:00 is the 6th in UTC
                               ("bbb", D("2026-12-05")): 4.0}
    assert len(db.read_ohlcv(engine, "2026-12-04", "2026-12-05")) == 2
    seen = db.read_first_seen(engine)
    assert seen.to_dict() == {"aaa": D("2026-12-04"), "bbb": D("2026-12-05")}  # close > 0 only


def test_as_of_with_a_partial_last_day(engine, monkeypatch):
    monkeypatch.setattr(daily, "MIN_COINS", 50)  # the synthetic market has 108 coins
    m = market()
    m = m[m["timestamp"] >= (LIVE - pd.Timedelta(days=HISTORY_DAYS + 30)).tz_localize("UTC")]
    # DB-D's pull lands a partial next day at an intraday time
    partial = m[m["timestamp"] == AS_OF.tz_localize("UTC")].head(30).copy()
    partial["timestamp"] = (AS_OF + pd.Timedelta(days=1, hours=2)).tz_localize("UTC")
    load_ohlcv(engine, pd.concat([m, partial], ignore_index=True))
    today = AS_OF + pd.Timedelta(days=1)
    start = LIVE - pd.Timedelta(days=HISTORY_DAYS)
    ohlcv = db.read_ohlcv(engine, start, today)
    seen = db.read_first_seen(engine)
    assert pick_as_of(ohlcv, today.date(), seen) == AS_OF
    expect = daily.normalize(m)
    expect = expect[expect["date"] >= start].sort_values(["slug", "date"], ignore_index=True)
    got = ohlcv[ohlcv["date"] <= AS_OF].sort_values(["slug", "date"], ignore_index=True)
    pd.testing.assert_frame_equal(got[list(expect.columns)], expect, check_dtype=False)


def test_rewind_refused_rerun_allowed(fresh):
    db.upsert(fresh, outputs(as_of="2026-12-06"))
    before = state(fresh)
    with pytest.raises(StateError, match="before the last written date 2026-12-06"):
        db.upsert(fresh, outputs(as_of="2026-12-05"))
    assert_same(state(fresh), before)
    db.upsert(fresh, outputs(as_of="2026-12-06"))
    assert_same(state(fresh), before)


def test_live_window_delete_is_bounded_by_as_of(fresh):
    db.upsert(fresh, outputs())
    with fresh.begin() as c:  # a row after as_of (only reachable by hand) is left alone
        c.exec_driver_sql("INSERT INTO signals_equity VALUES ('2026-12-09', 1, 1, 0, 0)")
    db.upsert(fresh, outputs())
    assert state(fresh)["signals_equity"]["date"].astype(str).iloc[-1] == "2026-12-09"


def test_live_start_mismatch_and_missing_meta_refused(fresh):
    db.upsert(fresh, outputs())
    before = state(fresh)
    with pytest.raises(StateError, match="differs from the stored live_start 2026-12-01"):
        db.upsert(fresh, outputs(as_of="2026-12-06", live="2026-12-02"))
    assert_same(state(fresh), before)
    with fresh.begin() as c:
        c.exec_driver_sql("DELETE FROM signals_meta")
    with pytest.raises(StateError, match="no live_start but signals_equity has rows"):
        db.upsert(fresh, outputs(as_of="2026-12-06"))


def test_first_run_then_a_later_run_keep_live_start(fresh, monkeypatch):
    monkeypatch.setattr(daily, "MIN_COINS", 50)  # the synthetic market has 108 coins
    monkeypatch.setattr(run.db, "engine_from_env", lambda: fresh)
    load_ohlcv(fresh, market())
    assert run.main(["--as-of", "2024-06-20"]) == 0
    assert run.main(["--as-of", "2024-06-30"]) == 0
    s = state(fresh)
    assert s["signals_meta"][["key", "value"]].values.tolist() == [["live_start", "2024-06-20"]]
    eq = s["signals_equity"]
    assert eq["date"].astype(str).tolist() == [str(d.date()) for d in pd.date_range("2024-06-20", AS_OF)]
    assert eq["equity"].iloc[0] == 100.0
    assert s["signals_market"]["date"].astype(str).tolist() == ["2024-06-20", "2024-06-30"]
    assert sorted(s["prism_scores"]["date"].astype(str).unique()) == ["2024-06-20", "2024-06-30"]
    entry = pd.to_datetime(s["signals_trades"]["entry_date"])
    assert ((entry >= D("2024-06-20")) & (entry <= AS_OF)).all()
    with fresh.connect() as c:  # the open trades of the last run equal its equity row
        assert c.exec_driver_sql("SELECT COUNT(*) FROM signals_trades WHERE status = 'open'").scalar() == \
            eq["open_trades"].iloc[-1]
    # a rewind and a different --live-start are refused, writing nothing
    assert run.main(["--as-of", "2024-06-25"]) == 1
    assert run.main(["--as-of", "2024-06-30", "--live-start", "2024-06-21"]) == 1
    assert_same(state(fresh), s)
    assert run.main(["--as-of", "2024-06-30"]) == 0  # the same day again: identical
    assert_same(state(fresh), s)
