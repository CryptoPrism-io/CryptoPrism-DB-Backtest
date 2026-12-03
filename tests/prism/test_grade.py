import numpy as np
import pandas as pd
import pytest

from prism.grade import (
    PART_NAMES, blend, extra_parts, grade, market_health, part_ranks, why_sentence,
)

D = pd.Timestamp("2020-03-01")


def _ranks(rows):
    df = pd.DataFrame(rows)
    for p in PART_NAMES:
        if p not in df:
            df[p] = np.nan
    if "date" not in df:
        df["date"] = D
    return df


def test_missing_part_spreads_weight_and_lowers_confidence():
    ranks = _ranks([{"slug": "a", "Liquidity": 90, "Volatility": 80, "Durability": 70}])
    w = {"Liquidity": 1, "Volatility": 1, "Durability": 1, "On-chain health": 1}
    out = grade(ranks, w)
    assert out.confidence.iloc[0] == pytest.approx(0.75)


def test_missing_part_is_never_zero():
    ranks = _ranks([
        {"slug": "a", "Liquidity": 90, "Volatility": 90, "Durability": 90},
        {"slug": "b", "Liquidity": 90, "Volatility": 90, "Durability": 90, "On-chain health": 50},
        {"slug": "c", "Liquidity": 10, "Volatility": 10, "Durability": 10},
    ])
    w = {"Liquidity": 1, "Volatility": 1, "Durability": 1, "On-chain health": 1}
    out = grade(ranks, w).set_index("slug")
    # a is judged on 90s only; counting the gap as zero would put it below b.
    assert out.grade["a"] > out.grade["b"]


def test_without_core_parts_status_is_not_graded():
    ranks = _ranks([{"slug": "a", "Momentum": 80, "Liquidity": 50}])
    row = grade(ranks, {p: 1 for p in PART_NAMES}).iloc[0]
    assert row.status == "not_graded" and np.isnan(row.grade)


def test_pegged_assets_are_not_ranked():
    ranks = _ranks([
        {"slug": "tether", "excluded": True},
        {"slug": "bitcoin", "excluded": False, "Liquidity": 50, "Volatility": 50, "Durability": 50},
    ])
    out = grade(ranks, {p: 1 for p in PART_NAMES})
    assert out.query("slug == 'tether'").status.eq("pegged").all()
    assert np.isnan(out.query("slug == 'tether'").grade.iloc[0])


def test_single_coin_day_ranks_fifty():
    ranks = _ranks([{"slug": "a", "Liquidity": 99, "Volatility": 1, "Durability": 5}])
    assert grade(ranks, {p: 1 for p in PART_NAMES}).grade.iloc[0] == 50


def test_eighty_means_healthier_than_eighty_percent():
    ranks = _ranks([
        {"slug": f"c{i}", "Liquidity": i * 7, "Volatility": i * 7, "Durability": i * 7}
        for i in range(11)
    ])
    day = grade(ranks, {p: 1 for p in PART_NAMES})
    assert sorted(day.grade) == [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]


def test_onchain_is_carried_at_most_21_days():
    onchain = pd.DataFrame({
        "token_id": ["bitcoin"], "score_date": [pd.Timestamp("2020-03-01")],
        "chain": ["btc"], "overall": [70.0], "network_activity": [60.0],
        "whale_behavior": [61.0], "holder_conviction": [62.0], "usage_growth": [63.0],
    })
    news = pd.DataFrame(columns=["slug", "date", "news_sentiment_1d", "news_sentiment_3d",
                                 "news_sentiment_7d", "news_volume_zscore_1d"])
    days = pd.DataFrame({"slug": "bitcoin", "date": pd.to_datetime(["2020-03-22", "2020-03-23"])})
    extra = extra_parts(onchain, news, days, {"bitcoin"}).set_index(["slug", "date"])
    assert extra.loc[("bitcoin", "2020-03-22")].onchain_health == 70
    assert np.isnan(extra.loc[("bitcoin", "2020-03-23")].onchain_health)


def test_news_all_zero_means_missing():
    news = pd.DataFrame({
        "slug": ["solana", "cardano"], "date": [D, D],
        "news_sentiment_1d": [0.0, 0.1], "news_sentiment_3d": [0.0, 0.2],
        "news_sentiment_7d": [0.0, 0.3], "news_volume_zscore_1d": [0.0, 1.0],
    })
    onchain = pd.DataFrame(columns=["token_id", "score_date", "chain", "overall", "network_activity",
                                    "whale_behavior", "holder_conviction", "usage_growth"])
    days = pd.DataFrame({"slug": ["solana", "cardano"], "date": [D, D]})
    extra = extra_parts(onchain, news, days, {"solana", "cardano"}).set_index(["slug", "date"])
    assert np.isnan(extra.loc[("solana", "2020-03-01")].news_tone)
    assert extra.loc[("cardano", "2020-03-01")].news_tone == pytest.approx(0.3)


def test_onchain_id_mapping_and_placeholder():
    cols = ["overall", "network_activity", "whale_behavior", "holder_conviction", "usage_growth"]
    onchain = pd.DataFrame({
        "token_id": ["binancecoin", "mystery", "near", "bitcoin"],
        "score_date": [D] * 4, "chain": ["x"] * 4,
        "overall": [60.0, 61.0, 50.0, 70.0],
        "network_activity": [60.0, 61.0, 50.0, 70.0], "whale_behavior": [60.0, 61.0, 50.0, 70.0],
        "holder_conviction": [60.0, 61.0, 50.0, 70.0], "usage_growth": [60.0, 61.0, 50.0, 70.0],
    })
    assert cols  # five score columns present
    news = pd.DataFrame(columns=["slug", "date", "news_sentiment_1d", "news_sentiment_3d",
                                 "news_sentiment_7d", "news_volume_zscore_1d"])
    days = pd.DataFrame({"slug": ["bnb", "near", "bitcoin"], "date": [D] * 3})
    extra = extra_parts(onchain, news, days, {"bnb", "near", "bitcoin"})
    e = extra.set_index("slug")
    assert e.onchain_health["bnb"] == 60
    assert np.isnan(e.onchain_health["near"])
    assert e.onchain_health["bitcoin"] == 70
    assert extra.attrs["onchain_unmatched"] == 1


def test_market_health_counts_coins_down_more_than_half():
    parts = pd.DataFrame({"slug": list("abcd"), "date": [D] * 4,
                          "drawdown_90": [-0.6, -0.55, -0.2, 0.0]})
    graded = parts[["slug", "date"]].assign(status="graded")
    assert market_health(parts, graded).loc["2020-03-01"] == pytest.approx(0.5)


def test_market_health_ignores_ungraded_coins():
    parts = pd.DataFrame({"slug": list("abc"), "date": [D] * 3, "drawdown_90": [-0.9, -0.9, 0.0]})
    graded = parts[["slug", "date"]].assign(status=["graded", "pegged", "graded"])
    assert market_health(parts, graded).loc["2020-03-01"] == pytest.approx(0.5)


def test_why_sentence_names_two_strongest_and_the_weakest():
    s = why_sentence({"Liquidity": 95, "Drawdown": 88, "Momentum": 12, "Volatility": 60})
    assert s == "Deep liquidity and small drawdowns; momentum is weak."


def test_why_sentence_covers_every_part():
    for p in PART_NAMES:
        others = [q for q in PART_NAMES if q != p][:3]
        s = why_sentence({others[0]: 90, others[1]: 80, others[2]: 70, p: 1})
        assert s.endswith("is weak.") and s[0].isupper() and s.count(";") == 1
        assert why_sentence({p: 90, others[0]: 10}) .endswith(".")


def test_volatility_lower_vol_ranks_higher():
    parts = pd.DataFrame({"slug": ["calm", "wild"], "date": [D, D],
                          "vol_30": [0.01, 0.20], "vol_180": [0.01, 0.20]})
    uni = parts[["slug", "date"]].assign(excluded=False)
    r = part_ranks(parts, uni).set_index("slug")
    assert r.Volatility["calm"] == 100 and r.Volatility["wild"] == 0


def test_drawdown_blend_uses_long_share():
    parts = pd.DataFrame({"slug": ["a", "b"], "date": [D, D],
                          "drawdown_30": [0.0, -0.5], "drawdown_180": [-0.9, -0.1]})
    uni = parts[["slug", "date"]].assign(excluded=False)
    r = part_ranks(parts, uni, long_share=0.75).set_index("slug")
    # a: short rank 100, long rank 0 -> 25; b: short 0, long 100 -> 75
    assert r.Drawdown["a"] == pytest.approx(25)
    assert r.Drawdown["b"] == pytest.approx(75)


def test_blend_falls_back_to_the_existing_side():
    s = pd.Series([10.0, np.nan, np.nan]); l = pd.Series([20.0, 30.0, np.nan])
    out = blend(s, l, 0.5)
    assert out.iloc[0] == 15 and out.iloc[1] == 30 and np.isnan(out.iloc[2])


def test_part_ranks_excludes_pegged_from_the_ranking():
    parts = pd.DataFrame({"slug": ["a", "b", "usdt"], "date": [D] * 3,
                          "durability": [10.0, 20.0, 99.0]})
    uni = parts[["slug", "date"]].assign(excluded=[False, False, True])
    r = part_ranks(parts, uni).set_index("slug")
    assert r.Durability["b"] == 100 and r.Durability["a"] == 0
    assert np.isnan(r.Durability["usdt"])


_NEWS_COLS = ["slug", "date", "news_sentiment_1d", "news_sentiment_3d",
              "news_sentiment_7d", "news_volume_zscore_1d"]
_OC_COLS = ["token_id", "score_date", "chain", "overall", "network_activity",
            "whale_behavior", "holder_conviction", "usage_growth"]


def test_news_is_carried_at_most_7_days():
    news = pd.DataFrame({"slug": ["solana"], "date": [D], "news_sentiment_1d": [0.1],
                         "news_sentiment_3d": [0.2], "news_sentiment_7d": [0.3],
                         "news_volume_zscore_1d": [1.0]})
    days = pd.DataFrame({"slug": "solana", "date": [D + pd.Timedelta(7, unit="D"), D + pd.Timedelta(8, unit="D")]})
    extra = extra_parts(pd.DataFrame(columns=_OC_COLS), news, days, {"solana"}).set_index("date")
    assert extra.news_tone[D + pd.Timedelta(7, unit="D")] == pytest.approx(0.3)
    assert np.isnan(extra.news_tone[D + pd.Timedelta(8, unit="D")])


def test_onchain_placeholder_blocks_older_score():
    row = lambda d, v: {"token_id": "bitcoin", "score_date": D + pd.Timedelta(d, unit="D"), "chain": "x",
                        "overall": v, "network_activity": v, "whale_behavior": v,
                        "holder_conviction": v, "usage_growth": v}
    onchain = pd.DataFrame([row(0, 70.0), row(7, 50.0)])
    onchain.loc[0, "network_activity"] = 65.0
    days = pd.DataFrame({"slug": "bitcoin", "date": [D + pd.Timedelta(d, unit="D") for d in (1, 9)]})
    extra = extra_parts(onchain, pd.DataFrame(columns=_NEWS_COLS), days, {"bitcoin"}).set_index("date")
    assert extra.onchain_health[D + pd.Timedelta(1, unit="D")] == 70
    assert np.isnan(extra.onchain_health[D + pd.Timedelta(9, unit="D")])


# ---- R19 / R21 / R22: one gradability path ----

def test_day_pct_is_public_and_gives_zero_to_hundred():
    from prism.grade import day_pct
    v = pd.Series([3.0, 1.0, np.nan, 2.0, 7.0])
    d = pd.Series([D, D, D, D, D + pd.Timedelta(days=1)])
    out = day_pct(v, d)
    assert out.iloc[:4].tolist()[:2] == [100.0, 0.0] and np.isnan(out.iloc[2]) and out.iloc[3] == 50.0
    assert out.iloc[4] == 50.0  # a lone coin on its day


def _three_coin_parts(dv_thin=5_000.0, history=(400, 400, 400)):
    return pd.DataFrame({
        "slug": ["a", "b", "thin"], "date": [D] * 3,
        "durability": [10.0, 20.0, 99.0], "drawdown_30": [-0.1, -0.2, 0.0], "drawdown_180": [-0.1, -0.2, 0.0],
        "vol_30": [0.02, 0.03, 0.01], "vol_180": [0.02, 0.03, 0.01],
        "dollar_volume_30": [1e6, 2e6, dv_thin], "turnover_30": [0.01, 0.02, 0.5],
        "history_days": list(history),
    })


def test_a_coin_under_the_volume_floor_is_not_graded_and_not_ranked():
    from prism.grade import gradable
    parts = _three_coin_parts()
    r = part_ranks(parts, parts[["slug", "date"]].assign(excluded=False)).set_index("slug")
    assert r.too_thin.tolist() == [False, False, True]
    assert r.Durability["a"] == 0 and r.Durability["b"] == 100  # the thin coin is outside the rank pool
    assert r.loc["thin", PART_NAMES].isna().all()
    assert gradable(r.reset_index()).tolist() == [True, True, False]
    out = grade(r.reset_index(), {p: 1 for p in PART_NAMES}).set_index("slug")
    assert out.status["thin"] == "not_graded" and out.reason["thin"] == "too thin to trade"
    assert np.isnan(out.grade["thin"]) and out.status["a"] == "graded"


def test_the_volume_floor_itself_is_tradeable():
    parts = _three_coin_parts(dv_thin=10_000.0)
    r = part_ranks(parts, parts[["slug", "date"]].assign(excluded=False))
    assert not r.too_thin.any()


def test_a_coin_needs_30_days_of_history():
    parts = _three_coin_parts(dv_thin=1e6, history=(400, 29, 30))
    r = part_ranks(parts, parts[["slug", "date"]].assign(excluded=False))
    assert r.too_new.tolist() == [False, True, False]
    out = grade(r, {p: 1 for p in PART_NAMES}).set_index("slug")
    assert out.status["b"] == "not_graded" and out.reason["b"] == "under 30 days of history"
    assert out.status["thin"] == "graded"


def test_grade_reasons():
    ranks = _ranks([
        {"slug": "peg", "excluded": True},
        {"slug": "core", "excluded": False, "Momentum": 80, "Liquidity": 50},
        {"slug": "ok", "excluded": False, "Liquidity": 50, "Volatility": 50, "Durability": 50},
    ])
    out = grade(ranks, {p: 1 for p in PART_NAMES}).set_index("slug")
    assert out.reason.to_dict() == {"peg": "pegged", "core": "core parts missing", "ok": ""}


def test_part_ranks_raises_when_a_row_is_missing_from_the_universe():
    parts = pd.DataFrame({"slug": ["a", "b"], "date": [D, D], "durability": [1.0, 2.0]})
    uni = parts.iloc[:1][["slug", "date"]].assign(excluded=False)
    with pytest.raises(ValueError, match="missing from the universe"):
        part_ranks(parts, uni)


def test_subset_weights_grade_the_same_coins_as_zero_padded_weights():
    # R22: presence and the core rule read every part, not only the weighted ones.
    ranks = _ranks([
        {"slug": "dur_only", "Durability": 60, "Liquidity": 50, "Volatility": 40},  # no Drawdown
        {"slug": "tail_only", "Drawdown": 60, "Liquidity": 50, "Tail risk": 40},
        {"slug": "no_liq", "Drawdown": 60, "Volatility": 50},
        {"slug": "full", "Drawdown": 70, "Liquidity": 70, "Volatility": 70, "Tail risk": 70},
    ])
    four = {"Liquidity": 45, "Volatility": 35, "Drawdown": 10, "Tail risk": 10}
    padded = {p: float(four.get(p, 0)) for p in PART_NAMES}
    a, b = grade(ranks, four), grade(ranks, padded)
    assert a.status.tolist() == b.status.tolist() == ["graded", "graded", "not_graded", "graded"]
    pd.testing.assert_series_equal(a.grade, b.grade)
