"""The why line, the market health row and the honest DMV reads (dmv_reads) of the daily job."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from prism.features import price_parts
from production import daily
from production.daily import (DMV_COLUMNS, HISTORY_DAYS, PRISM_MARKET_COLUMNS, TrendChoices, first_seen,
                              load_trend_choices, prism_ranks, why_text)
from tests.production.test_production_daily import AS_OF, LIVE, market, run
from trend.direction import direction
from trend.features import window_features
from trend.reads import graded_for_trend, reads

PANEL_FIXED = Path("data/portfolio/panel_fixed_0.5.parquet")
D = pd.Timestamp


@pytest.fixture(scope="module")
def mkt():
    """The synthetic market plus a pegged coin (tether) and a coin listed ten days before as_of."""
    m = market()
    tether = m[m["slug"] == "n000"].assign(slug="tether", symbol="USDT", open=1.0, high=1.0, low=1.0, close=1.0)
    new = m[(m["slug"] == "n001") & (m["timestamp"] > (AS_OF - pd.Timedelta(days=10)).tz_localize("UTC"))]
    return pd.concat([m, tether, new.assign(slug="newcoin", symbol="NEW")], ignore_index=True)


@pytest.fixture(scope="module")
def out(mkt):
    return run(mkt)


@pytest.fixture(scope="module")
def frame(mkt):
    f = daily.normalize(mkt)
    return f[(f["date"] >= LIVE - pd.Timedelta(days=HISTORY_DAYS)) & (f["date"] <= AS_OF)]


@pytest.fixture(scope="module")
def ranks_day(mkt, frame):
    r = prism_ranks(frame, first_seen(mkt))
    return r[r["date"] == AS_OF].reset_index(drop=True)


# why ----------------------------------------------------------------------------------------------

def test_why_text_names_top2_and_bottom1():
    assert why_text({"Liquidity": 90, "Volatility": 20, "Drawdown": 80, "Tail risk": 10}) == \
        "Deep liquidity and small drawdowns, but heavy crash days."
    assert why_text({"Liquidity": 5, "Volatility": 95, "Drawdown": 40, "Tail risk": 70}) == \
        "Calm prices and mild crash days, but thin trading."
    assert why_text({"Liquidity": 60, "Volatility": 10, "Drawdown": 30, "Tail risk": 99}) == \
        "Mild crash days and deep liquidity, but large swings."
    # a missing part is skipped; a tie keeps the fixed part order (Liquidity, Volatility, Drawdown, Tail risk)
    assert why_text({"Liquidity": 50, "Volatility": np.nan, "Drawdown": 50, "Tail risk": 60}) == \
        "Mild crash days and deep liquidity, but drawdown is its relative weak spot."
    assert why_text({"Liquidity": 50, "Volatility": np.nan, "Drawdown": np.nan, "Tail risk": np.nan}) is None


def test_why_claims_only_what_the_ranks_support():
    """Ruling W1: high phrases need rank >= 50, low phrases need rank < 50."""
    # bitcoin-like: every part above the median, so the lowest is only a relative weak spot
    assert why_text({"Liquidity": 62.8, "Volatility": 97.2, "Drawdown": 83.2, "Tail risk": 98.1}) == \
        "Mild crash days and calm prices, but liquidity is its relative weak spot."
    assert why_text({"Liquidity": 99, "Volatility": 70, "Drawdown": 60, "Tail risk": 55.5}) == \
        "Deep liquidity and calm prices, but tail risk is its relative weak spot."
    # every part below the median: no strengths are claimed
    assert why_text({"Liquidity": 40, "Volatility": 30, "Drawdown": 20, "Tail risk": 10}) == \
        "No standout strengths; heavy crash days."
    # one strength only: the second-highest part (below 50) is not named as a strength
    assert why_text({"Liquidity": 70, "Volatility": 40, "Drawdown": 30, "Tail risk": 20}) == \
        "Deep liquidity, but heavy crash days."
    # the normal case
    assert why_text({"Liquidity": 90, "Volatility": 20, "Drawdown": 80, "Tail risk": 10}) == \
        "Deep liquidity and small drawdowns, but heavy crash days."


def test_why_is_stored_for_graded_coins_only(out):
    ps = out.prism_scores
    graded = ps["status"] == "graded"
    assert graded.any()
    assert ps.set_index("slug").loc[["tether", "newcoin"], "status"].tolist() == ["pegged",
                                                                                 "under 30 days of history"]
    assert ps.loc[graded, "why"].notna().all() and ps.loc[~graded, "why"].isna().all()
    row = ps.loc[graded].iloc[0]
    parts = {"Liquidity": row["liquidity"], "Volatility": row["volatility"], "Drawdown": row["drawdown"],
             "Tail risk": row["tail_risk"]}
    assert row["why"] == why_text(parts)


# market health ------------------------------------------------------------------------------------

def _coin(slug, closes, end):
    dates = pd.date_range(end=end, periods=len(closes))
    return pd.DataFrame({"slug": slug, "date": dates, "close": closes, "volume": 1e6, "market_cap": 1e8})


def test_crash_share():
    end = D("2025-06-30")
    n = 120
    flat = np.full(n, 100.0)
    old_peak = flat.copy()
    old_peak[:20] = 400.0  # the peak is more than 90 days back: not a crash on the 90-day high
    crashed = flat.copy()
    crashed[-1] = 49.0  # 51% below its 90-day high
    edge = flat.copy()
    edge[-1] = 50.0  # exactly 50% below: not "more than 50%"
    pegged = flat.copy()
    pegged[-1] = 10.0  # crashed but not graded
    ohlcv = pd.concat([_coin("old", old_peak, end), _coin("crash", crashed, end), _coin("edge", edge, end),
                       _coin("peg", pegged, end)], ignore_index=True)
    parts = price_parts(ohlcv)
    g = pd.DataFrame({"slug": ["old", "crash", "edge", "peg"], "date": end,
                      "grade": [10.0, 40.0, 90.0, np.nan], "status": ["graded", "graded", "graded", "pegged"]})
    row = daily.prism_market(end, g, parts[parts["date"] == end])
    assert list(row.columns) == PRISM_MARKET_COLUMNS
    r = row.iloc[0]
    assert r["date"] == end and r["n_graded"] == 3
    assert r["crash_share"] == pytest.approx(1 / 3)
    assert r["median_grade"] == 40.0


def test_market_row_matches_raw_closes(mkt, out):
    """crash_share from raw closes: graded coins whose close is more than 50% below their 90-day max close."""
    pm = out.prism_market
    assert list(pm.columns) == PRISM_MARKET_COLUMNS and len(pm) == 1
    ps = out.prism_scores
    graded = ps.loc[ps["status"] == "graded"]
    f = daily.normalize(mkt)
    win = f[(f["date"] > AS_OF - pd.Timedelta(days=90)) & (f["date"] <= AS_OF)]
    peak = win.groupby("slug")["close"].max()
    last = win[win["date"] == AS_OF].set_index("slug")["close"]
    crash = (last / peak - 1 < -0.5).reindex(graded["slug"])
    r = pm.iloc[0]
    assert r["n_graded"] == len(graded)
    assert r["crash_share"] == pytest.approx(crash.mean())
    assert r["median_grade"] == pytest.approx(graded["grade"].median())


# dmv reads ----------------------------------------------------------------------------------------

def _research(ohlcv, panel_day, as_of, long_share):
    """trend.reads on research inputs: features from the whole given OHLCV, graded from the panel."""
    feats = window_features(ohlcv)
    feats = feats[feats["date"] == as_of].reset_index(drop=True)
    g = panel_day[["slug", "date"]].assign(graded=graded_for_trend(panel_day, ohlcv).to_numpy(bool))
    g = feats[["slug", "date"]].merge(g, on=["slug", "date"], how="left")
    graded = pd.Series(g["graded"].astype("boolean").fillna(False).to_numpy(bool), index=feats.index)
    r = reads(feats, graded, panel_day, long_share)
    r["word"] = direction(feats, long_share, load_trend_choices().strong)
    return r[graded.to_numpy()].set_index("slug")


def _compare(prod: pd.DataFrame, research: pd.DataFrame):
    p = prod.set_index("slug")
    assert sorted(p.index) == sorted(research.index)
    research = research.reindex(p.index)
    for ours, theirs in (("trend", "trend_c"), ("trend", "base_return"), ("trend_quality", "base_vol"),
                         ("risk_adj_return", "rar_c")):
        np.testing.assert_allclose(p[ours].to_numpy(float), research[theirs].to_numpy(float), atol=1e-9,
                                   rtol=0, err_msg=ours)
    pd.testing.assert_series_equal(p["direction"], research["word"], check_names=False)


def test_dmv_reads_match_research_functions(mkt, out, ranks_day):
    dmv = out.dmv_reads
    assert list(dmv.columns) == DMV_COLUMNS
    assert (dmv["date"] == AS_OF).all() and dmv["slug"].is_unique and len(dmv) > 50
    assert not {"tether", "newcoin"} & set(dmv["slug"])
    ohlcv = daily.normalize(mkt)
    _compare(dmv, _research(ohlcv[ohlcv["date"] <= AS_OF], ranks_day, AS_OF, 0.5))


@pytest.mark.skipif(not PANEL_FIXED.exists(), reason="sealed data not present")
def test_dmv_reads_match_research_functions_on_local_window():
    """On the local parquet, as_of 2025-11-30: the job's reads equal trend.reads on research inputs (the
    research Prism panel, features from a longer window) to 1e-9."""
    from prism.research import load_ohlcv

    as_of, live = D("2025-11-30"), D("2025-09-01")
    ohlcv = load_ohlcv()
    ohlcv = ohlcv[ohlcv["date"] <= as_of]
    seen = first_seen(ohlcv)
    frame = ohlcv[ohlcv["date"] >= live - pd.Timedelta(days=HISTORY_DAYS)]
    ranks = prism_ranks(frame, seen)
    prod = daily.dmv_reads(frame, ranks[ranks["date"] == as_of], seen, as_of, load_trend_choices())
    panel_day = pd.read_parquet(PANEL_FIXED, filters=[("date", "==", as_of)]).reset_index(drop=True)
    research = _research(ohlcv[ohlcv["date"] >= as_of - pd.Timedelta(days=200)], panel_day, as_of, 0.5)
    # graded_for_trend counts 90 days from the first OHLCV row ever, so it gets the whole history
    g = graded_for_trend(panel_day, ohlcv).to_numpy(bool)
    assert sorted(research.index) == sorted(panel_day.loc[g, "slug"])
    _compare(prod, research)
    assert len(prod) > 700


def test_bitcoin_has_no_risk_adjusted_return(out):
    dmv = out.dmv_reads.set_index("slug")
    btc = dmv.loc["bitcoin"]
    assert pd.isna(btc["risk_adj_return"])
    assert pd.notna(btc["trend"]) and pd.notna(btc["trend_quality"]) and isinstance(btc["direction"], str)
    others = dmv.drop(index="bitcoin")
    assert others["risk_adj_return"].notna().all()
    for col in ("trend", "trend_quality", "risk_adj_return"):
        assert others[col].between(0, 100).all()


def test_direction_uses_stored_cuts(mkt, frame, ranks_day):
    stored = json.loads(Path("reports/trend/choices.json").read_text())
    ch = load_trend_choices()
    s = stored["strong"]
    assert ch == TrendChoices(0.5, (s["up_return_cut"], s["up_slope_cut"], s["down_return_cut"],
                                    s["down_slope_cut"]))
    assert ch.long_share == stored["long_share"]

    seen = first_seen(mkt)
    base = daily.dmv_reads(frame, ranks_day, seen, AS_OF, ch).set_index("slug")["direction"]
    feats = window_features(frame)
    feats = feats[feats["date"] == AS_OF].set_index("slug").reindex(base.index)
    pd.testing.assert_series_equal(base, direction(feats, 0.5, ch.strong), check_names=False)
    # zero cuts make every trend strong; huge cuts make none strong: the words follow the cuts given
    zero = daily.dmv_reads(frame, ranks_day, seen, AS_OF, TrendChoices(0.5, (0.0, 0.0, 0.0, 0.0)))
    huge = daily.dmv_reads(frame, ranks_day, seen, AS_OF, TrendChoices(0.5, (1e9, 1e9, 1e9, 1e9)))
    zero, huge = zero.set_index("slug")["direction"], huge.set_index("slug")["direction"]
    up, down = base.isin(["Uptrend", "Strong uptrend"]), base.isin(["Downtrend", "Strong downtrend"])
    assert up.any() and down.any()
    assert (zero[up] == "Strong uptrend").all() and (zero[down] == "Strong downtrend").all()
    assert (huge[up] == "Uptrend").all() and (huge[down] == "Downtrend").all()
