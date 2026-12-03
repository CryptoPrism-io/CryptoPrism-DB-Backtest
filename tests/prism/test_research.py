import pandas as pd

from prism.grade import PART_NAMES
from prism.research import bad_slug_count, coverage_by_year


def test_bad_slug_count_finds_nan_and_literal_strings():
    df = pd.DataFrame({"slug": ["bitcoin", "NA", "null", None, "ok"]})
    assert bad_slug_count({"x": df})["x"] == 3


def test_coverage_counts_only_graded_rows():
    rows = []
    for slug, excluded in [("a", False), ("b", True), ("c", False)]:
        r = {"slug": slug, "date": pd.Timestamp("2020-01-01"), "excluded": excluded,
             "crash": slug == "a", "death_180": False, "left_list_180": False}
        r.update({p: 50.0 for p in PART_NAMES})
        rows.append(r)
    panel = pd.DataFrame(rows)
    panel.loc[panel["slug"] == "c", ["Durability", "Drawdown"]] = float("nan")  # core rule fails
    cov = coverage_by_year(panel)
    assert cov["coins"].loc[2020, "graded_coins"] == 1
    assert cov["label_shares"].loc[2020, "crash"] == 1.0


def test_wins_since_uses_only_later_years_and_its_own_threshold():
    rows = []
    for year in (2018, 2019, 2020):
        rows.append({"method": "M0", "year": year, "auc_crash": .5, "auc_death": .5, "median_daily_rank_change": 6.0})
        better = .4 if year == 2018 else .6
        rows.append({"method": "M1", "year": year, "auc_crash": better, "auc_death": better, "median_daily_rank_change": 3.0})
    from prism.research import wins_since
    r = wins_since(pd.DataFrame(rows), "M1", 2019, 2)
    assert r["years_beaten_crash"] == 2 and r["wins"]
    assert not wins_since(pd.DataFrame(rows), "M1", 2018, 3)["wins"]


def test_graded_mask_is_the_shared_gradability_rule():
    from prism.grade import gradable
    from prism.research import graded_mask
    rows = []
    for slug, thin, new in [("a", False, False), ("b", True, False), ("c", False, True)]:
        r = {"slug": slug, "date": pd.Timestamp("2020-01-01"), "excluded": False,
             "too_thin": thin, "too_new": new}
        r.update({p: 50.0 for p in PART_NAMES})
        rows.append(r)
    panel = pd.DataFrame(rows)
    assert graded_mask(panel).tolist() == [True, False, False]
    assert graded_mask(panel).equals(gradable(panel))


def _synthetic_sources(n_coins=6, n_days=320, seed=0):
    """Hand-made OHLCV, PIT DMV, on-chain and news frames (no real data)."""
    import numpy as np
    rng = np.random.default_rng(seed)
    days = pd.date_range("2020-01-01", periods=n_days)
    rows = []
    for i in range(n_coins):
        close = 10 * np.exp(np.cumsum(rng.normal(0, 0.05, n_days)))
        vol = rng.uniform(5e3, 5e6, n_days) if i else np.full(n_days, 2e3)  # c0 is under the floor
        start = 0 if i < 4 else 100  # two late listings
        for k in range(start, n_days):
            if i == 5 and 200 <= k < 215:
                continue  # a gap
            rows.append((f"c{i}", f"C{i}", days[k], close[k], close[k], close[k], close[k], vol[k], close[k] * 1e6))
    ohlcv = pd.DataFrame(rows, columns=["slug", "symbol", "date", "open", "high", "low", "close", "volume", "market_cap"])
    pit = ohlcv[["slug", "date"]].copy()
    for c in ("durability_score", "momentum_score", "valuation_score"):
        pit[c] = rng.uniform(-100, 100, len(pit))
    onchain = pd.DataFrame(columns=["token_id", "score_date", "chain", "overall", "network_activity",
                                    "whale_behavior", "holder_conviction", "usage_growth"])
    news = pd.DataFrame(columns=["slug", "date", "news_sentiment_1d", "news_sentiment_3d",
                                 "news_sentiment_7d", "news_volume_zscore_1d"])
    return ohlcv, pit, onchain, news


def test_panel_is_truncation_invariant():
    # Every input column on or before T is identical whether the data stop at T or run past it.
    from prism.research import build_panel
    ohlcv, pit, onchain, news = _synthetic_sources()
    T = pd.Timestamp("2020-08-15")
    full = build_panel(ohlcv, pit, onchain, news, 0.8)
    cut = build_panel(ohlcv[ohlcv.date <= T], pit[pit.date <= T], onchain, news, 0.8)
    cols = [*PART_NAMES, "excluded", "too_thin", "too_new", "momentum", "risk_adjusted_return", "dollar_volume_30"]
    a = full[full.date <= T].set_index(["slug", "date"])[cols].sort_index()
    b = cut.set_index(["slug", "date"])[cols].sort_index()
    pd.testing.assert_frame_equal(a, b)
    assert a["too_thin"].loc["c0"].iloc[-1] and a["too_new"].loc["c4"].iloc[0]
    # labels whose horizon passes T are unknown in the truncated panel
    late = cut[cut.date > T - pd.Timedelta(days=90)]
    assert late["crash"].isna().all() and late["death_180"].isna().all()
    assert not full.duplicated(["slug", "date"]).any()


def test_death_by_cause_counts_graded_deaths_per_year():
    from prism.research import death_by_cause
    rows = []
    for slug, sil, vol, ok in [("a", True, False, True), ("b", False, True, True), ("c", True, True, True),
                               ("d", False, False, True), ("e", True, False, False)]:
        r = {"slug": slug, "date": pd.Timestamp("2020-01-01"), "excluded": not ok,
             "death_by_silence": sil, "death_by_volume": vol, "death_180": sil or vol}
        r.update({p: 50.0 for p in PART_NAMES})
        rows.append(r)
    t = death_by_cause(pd.DataFrame(rows)).loc[2020]
    assert (t.deaths, t.silence_only, t.volume_only, t.both) == (3, 1, 1, 1)
    assert t.known_rows == 4
