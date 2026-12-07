import numpy as np
import pandas as pd
import pytest

from portfolio.data import daily_grades
from production.daily import (HISTORY_DAYS, MIN_COINS, Outputs, StaleData, check_fresh, compute, first_seen,
                              load_rules, prism_ranks)
from signals.data import inputs_from_ohlcv
from signals.features import features
from signals.page import LABEL
from signals.rules import _raw
from signals.sim import Config, simulate

RULES = Config("A", "B", 3.0, 50.0, "long")
AS_OF = pd.Timestamp("2024-06-30")
LIVE = pd.Timestamp("2024-04-01")
DATES = pd.date_range("2023-01-01", AS_OF)
N_NOISE = 105  # with the two breakout coins and bitcoin, more than the 100-coin universe


def _coin(slug, close, volume, rng, hl=0.03):
    close = np.asarray(close, float)
    return pd.DataFrame({
        "slug": slug, "symbol": slug.upper()[:6], "timestamp": DATES.tz_localize("UTC"),
        "open": np.concatenate(([close[0]], close[:-1])), "high": close * (1 + hl), "low": close * (1 - hl),
        "close": close, "volume": volume * np.exp(rng.normal(0, 0.05, len(close))), "market_cap": close * 1e7,
    })


def market(bear=False, seed=0):
    """Bitcoin trending up (or falling hard over the last 45 days), 105 noisy coins, and two calm
    uptrends whose volume quadruples over the last 5 days: 'brk' (most liquid) and 'brkthin'
    (least liquid, so outside the top 100)."""
    rng = np.random.default_rng(seed)
    n = len(DATES)
    t = np.arange(n)
    btc = 30000 * np.exp(0.002 * t + rng.normal(0, 0.02, n).cumsum())
    if bear:
        btc = btc * np.concatenate((np.ones(n - 45), np.linspace(1, 0.45, 45)))
    rows = [_coin("bitcoin", btc, 3e10, rng, 0.02)]
    rows[0]["market_cap"] = btc * 19e6
    for i in range(N_NOISE):
        close = (20 + i) * np.exp(rng.normal(0, 0.04, n).cumsum())
        rows.append(_coin(f"n{i:03d}", close, 1e7 * (1 + i / 10), rng))
    surge = np.where(t >= n - 5, 4.0, 1.0)
    for slug, vol in (("brk", 1e9), ("brkthin", 2e4)):
        close = 50 * np.exp(0.004 * t + rng.normal(0, 0.008, n).cumsum())
        rows.append(_coin(slug, close, vol * surge, rng, 0.01))
    return pd.concat(rows, ignore_index=True)


def run(ohlcv, as_of=AS_OF, live=LIVE):
    return compute(ohlcv, as_of.date(), live.date(), RULES, first_seen=first_seen(ohlcv), sha="abc1234")


@pytest.fixture(scope="module")
def bull():
    m = market()
    return m, run(m)


@pytest.fixture(scope="module")
def bear():
    m = market(bear=True)
    return m, run(m)


def _daily(ohlcv):
    d = ohlcv.assign(date=pd.to_datetime(ohlcv["timestamp"]).dt.tz_localize(None)).drop(columns="timestamp")
    return d


# freshness ---------------------------------------------------------------------------------------

def _fresh_frame(last_day, n_coins=MIN_COINS):
    dates = pd.date_range(last_day - pd.Timedelta(days=100), last_day)
    rows = [pd.DataFrame({"slug": f"c{i}", "symbol": "C", "date": dates, "open": 1.0, "high": 1.0, "low": 1.0,
                          "close": 2.0, "volume": 1e6, "market_cap": 1e8}) for i in range(n_coins - 1)]
    rows.append(pd.DataFrame({"slug": "bitcoin", "symbol": "BTC", "date": dates, "open": 1.0, "high": 1.0,
                              "low": 1.0, "close": 1.0, "volume": 2e10, "market_cap": 1e12}))
    return pd.concat(rows, ignore_index=True)


def test_fresh_ohlcv_passes():
    check_fresh(_fresh_frame(pd.Timestamp("2026-12-05")), pd.Timestamp("2026-12-06").date(), {"c1", "bitcoin"})


def test_stale_ohlcv_raises():
    with pytest.raises(StaleData, match="before yesterday"):
        check_fresh(_fresh_frame(pd.Timestamp("2026-12-04")), pd.Timestamp("2026-12-06").date())


def test_partial_day_raises():
    f = _fresh_frame(pd.Timestamp("2026-12-05"))
    with pytest.raises(StaleData, match="only 499 coins"):
        check_fresh(f[~((f["slug"] == "c3") & (f["date"] == f["date"].max()))], pd.Timestamp("2026-12-06").date())


def test_late_held_coin_warns_but_passes(caplog):
    # Ruling S3: a held coin without yesterday's row is reported, not a failure
    f = _fresh_frame(pd.Timestamp("2026-12-05"), MIN_COINS + 1)
    late = f[~((f["slug"] == "c7") & (f["date"] == f["date"].max()))]
    assert check_fresh(late, pd.Timestamp("2026-12-06").date(), {"c1"}) == []
    with caplog.at_level("WARNING"):
        assert check_fresh(late, pd.Timestamp("2026-12-06").date(), {"c1", "c7"}) == ["c7"]
    assert "c7" in caplog.text


def test_volume_not_in_usd_raises():
    f = _fresh_frame(pd.Timestamp("2026-12-05"))
    f.loc[f["slug"] == "bitcoin", "volume"] = 1e5  # coins, not USD: volume / market cap = 1e-7
    with pytest.raises(ValueError, match="not in USD"):
        check_fresh(f, pd.Timestamp("2026-12-06").date())


def test_compute_reports_a_late_held_coin(bull):
    m, out = bull
    held = out.trades.loc[out.trades["status"] == "open", "slug"]
    assert len(held), "the bull market should leave a trade open on as_of"
    assert out.market["stale_held"].iloc[0] == ""
    slug = held.iloc[0]
    late = run(m[~((m["slug"] == slug) & (m["timestamp"] == AS_OF.tz_localize("UTC")))])
    assert late.market["stale_held"].iloc[0] == slug
    t = late.trades.set_index("trade_id")
    assert (t.loc[t["slug"] == slug, "status"] == "open").any()  # kept open at its last close, not delisted


def test_compute_needs_the_history_start():
    m = market()
    short = m[m["timestamp"] > (LIVE - pd.Timedelta(days=HISTORY_DAYS)).tz_localize("UTC")]
    with pytest.raises(ValueError, match="needs"):
        run(short)


# market, window, watchlist -----------------------------------------------------------------------

def test_outputs_have_the_table_columns(bull):
    _, out = bull
    assert isinstance(out, Outputs)
    assert list(out.prism_scores) == ["date", "slug", "grade", "status", "liquidity", "volatility", "drawdown",
                                      "tail_risk", "why"]
    assert list(out.market) == ["date", "mode", "window_open", "n_breakouts", "btc_close", "btc_ma200",
                                "rules_version", "stale_held", "coverage"]
    assert list(out.watchlist) == ["date", "slug", "symbol", "strength", "ref_price", "atr14", "stop",
                                   "trail_rule", "size_pct", "grade", "label"]
    assert list(out.trades) == ["trade_id", "slug", "entry_date", "entry_px", "stop0", "exit_date", "exit_px",
                                "reason", "r_multiple", "pnl", "status"]
    assert list(out.equity) == ["date", "equity", "btc_equity", "drawdown", "open_trades"]
    assert out.market["rules_version"].iloc[0] == "A-B-k3-f50-L@abc1234"
    assert out.prism_scores["slug"].is_unique and (out.prism_scores["date"] == AS_OF).all()
    assert set(out.prism_scores["status"]) <= {"graded", "pegged", "too thin to trade",
                                               "under 30 days of history", "core parts missing"}


def test_window_closed_in_bear_regime_has_empty_watchlist(bear):
    _, out = bear
    mk = out.market.iloc[0]
    assert mk["mode"] == "bear" and mk["btc_close"] < mk["btc_ma200"]
    assert not mk["window_open"]
    assert out.watchlist.empty and list(out.watchlist.columns)[0] == "date"


def test_watchlist_only_graded_top100_breakouts(bull):
    m, out = bull
    mk, wl = out.market.iloc[0], out.watchlist
    assert mk["mode"] == "bull" and mk["window_open"] and mk["n_breakouts"] == len(wl) > 0
    assert "brk" in set(wl["slug"]) and "brkthin" not in set(wl["slug"])
    # brkthin fires the raw breakout rule but is outside the top 100 by volume
    d = _daily(m)
    grades = daily_grades(prism_ranks(d[d["date"] >= LIVE - pd.Timedelta(days=HISTORY_DAYS)], first_seen(d)))
    inp = inputs_from_ohlcv(d[d["date"] >= LIVE - pd.Timedelta(days=HISTORY_DAYS)], grades)
    feat = features(inp)
    raw = _raw(feat, inp, "B", "long").loc[AS_OF]
    assert "brkthin" not in inp.universe.columns  # never in the top 100
    wide_inp = inputs_from_ohlcv(d[d["date"] >= LIVE - pd.Timedelta(days=HISTORY_DAYS)], grades, top_n=200)
    assert _raw(features(wide_inp), wide_inp, "B", "long").loc[AS_OF, "brkthin"] > 0  # but it breaks out
    gd = grades[grades["date"] == AS_OF].set_index("slug")["grade"]
    assert "brkthin" in gd.index  # graded, but not top 100
    for _, r in wl.iterrows():
        assert inp.universe.loc[AS_OF, r["slug"]] and not inp.raw_jump.loc[AS_OF, r["slug"]]
        assert r["grade"] == pytest.approx(gd[r["slug"]]) and r["grade"] >= 50
        assert raw[r["slug"]] == pytest.approx(r["strength"])
    ps = out.prism_scores.set_index("slug")
    assert (ps.loc[wl["slug"], "status"] == "graded").all()
    # ranked by strength, highest first
    assert list(wl["strength"]) == sorted(wl["strength"], reverse=True)
    assert (wl["label"] == LABEL).all()
    assert LABEL == "Lower risk than holding Bitcoin in our tests; coin picks not yet proven better than random."


def test_entry_zone_stop_and_size_formulas(bull):
    m, out = bull
    wl = out.watchlist
    d = _daily(m)
    close = d[d["date"] == AS_OF].set_index("slug")["close"]
    for _, r in wl.iterrows():
        assert r["ref_price"] == close[r["slug"]]  # the D close
        assert r["atr14"] > 0
        assert r["stop"] == pytest.approx(r["ref_price"] - 3 * r["atr14"], rel=1e-12)
        assert r["size_pct"] == pytest.approx(100 * min(0.01 * r["ref_price"] / (3 * r["atr14"]), 0.20), rel=1e-12)
        assert 0 < r["size_pct"] <= 20
        assert "next open" in r["trail_rule"] and "3 × ATR(14) below your fill" in r["trail_rule"]


# the model book ----------------------------------------------------------------------------------

def test_record_equals_simulator_over_live_window(bull):
    m, out = bull
    d = _daily(m)
    frame = d[d["date"] >= LIVE - pd.Timedelta(days=HISTORY_DAYS)]
    inp = inputs_from_ohlcv(frame, daily_grades(prism_ranks(frame, first_seen(d))))
    res = simulate(inp, features(inp), RULES, LIVE, AS_OF, funding=0.10, cost=0.002, delist_grace_days=7)
    t = res.trades
    assert len(t) > 0
    tr = out.trades
    assert list(tr["trade_id"]) == list(t["slug"] + ":" + t["entry_date"].dt.strftime("%Y-%m-%d"))
    for c in ("slug", "entry_date", "entry_px", "stop0", "exit_date", "exit_px", "reason", "r_multiple", "pnl"):
        pd.testing.assert_series_equal(tr[c], t[c], check_names=False)
    assert (tr["status"] == np.where(t["reason"] == "open", "open", "closed")).all()
    assert (t["entry_date"] > LIVE).all()  # signalled on or after the launch
    eq = out.equity.set_index("date")
    np.testing.assert_array_equal(eq["equity"].to_numpy(), res.equity["equity"].to_numpy())
    assert eq.index[0] == LIVE and eq.index[-1] == AS_OF and eq["equity"].iloc[0] == 100.0
    btc = inp.close_c["bitcoin"].loc[LIVE:AS_OF]
    np.testing.assert_allclose(eq["btc_equity"], 100 * btc / btc.iloc[0], rtol=1e-12)
    assert eq["btc_equity"].iloc[0] == 100.0
    np.testing.assert_allclose(eq["drawdown"], eq["equity"] / eq["equity"].cummax() - 1)
    assert eq.loc[AS_OF, "open_trades"] == (tr["status"] == "open").sum()
    assert eq["equity"].iloc[-1] - 100 == pytest.approx(t["pnl"].sum(), abs=1e-9)


def test_point_in_time(bull):
    m, out = bull
    later = pd.date_range(AS_OF + pd.Timedelta(days=1), periods=10, tz="UTC")
    extra = m[m["timestamp"].isin(DATES[-10:].tz_localize("UTC"))].copy()
    extra["timestamp"] = np.tile(later, len(extra) // 10)
    extra[["open", "high", "low", "close"]] *= 25.0  # spikes that a look-ahead would clean or trade on
    extra["volume"] *= 50
    after = run(pd.concat([m, extra], ignore_index=True))
    for name in ("prism_scores", "market", "watchlist", "trades", "equity", "prism_market", "dmv_reads"):
        pd.testing.assert_frame_equal(getattr(after, name), getattr(out, name))


def test_frozen_rules_load():
    cfg = load_rules()
    assert cfg == RULES and cfg.name == "A-B-k3-f50-L"
