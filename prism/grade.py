"""Daily Prism grade: part ranks, weighted grade, confidence, why sentence, market health.

Every rank is a daily 0..100 percentile among graded (not excluded) coins,
higher = healthier. A missing part is skipped, never counted as zero.
"""
import numpy as np
import pandas as pd

PART_NAMES = [
    "Durability", "Momentum", "Drawdown", "Tail risk", "Volatility",
    "Liquidity", "Risk-adjusted return", "On-chain health", "News tone",
]
CORE_RULE = "(Durability or Drawdown) and Liquidity and (Volatility or Tail risk)"

CARRY_DAYS = 21
NEWS_CARRY_DAYS = 7
ID_TO_SLUG = {"binancecoin": "bnb", "ripple": "xrp"}
ONCHAIN_SCORES = ["overall", "network_activity", "whale_behavior", "holder_conviction", "usage_growth"]
NEWS_FIELDS = ["news_sentiment_1d", "news_sentiment_3d", "news_sentiment_7d", "news_volume_zscore_1d"]

# One phrase pair per part: (strong, weak). The weak phrase names what is weak
# and is followed by "is weak".
PHRASES = {
    "Durability": ("long-term durability", "durability"),
    "Momentum": ("strong momentum", "momentum"),
    "Drawdown": ("small drawdowns", "drawdown control"),
    "Tail risk": ("mild tail risk", "tail-risk protection"),
    "Volatility": ("low volatility", "price stability"),
    "Liquidity": ("deep liquidity", "liquidity"),
    "Risk-adjusted return": ("good risk-adjusted return", "risk-adjusted return"),
    "On-chain health": ("healthy on-chain activity", "on-chain activity"),
    "News tone": ("positive news tone", "news tone"),
}


def blend(short: pd.Series, long: pd.Series, long_share: float) -> pd.Series:
    mixed = (1 - long_share) * short + long_share * long
    return mixed.where(short.notna() & long.notna(), short.fillna(long))


def _scaled_rank(values: pd.Series, date: pd.Series, graded: pd.Series) -> pd.Series:
    """(rank - 1) / (n - 1) * 100 per date over graded coins with a value; one coin gets 50."""
    v = values.where(graded)
    g = v.groupby(date)
    rank = g.rank(method="average")
    n = g.transform("count")
    return ((rank - 1) / (n - 1).where(n > 1) * 100).where(n != 1, 50.0).where(v.notna())


def part_ranks(parts: pd.DataFrame, universe: pd.DataFrame, long_share: float = 0.67) -> pd.DataFrame:
    df = parts.merge(universe[["slug", "date", "excluded"]], on=["slug", "date"], how="left")
    df["excluded"] = df["excluded"].fillna(False).astype(bool)
    graded, date = ~df["excluded"], df["date"]

    def rk(col: str) -> pd.Series:
        if col not in df:
            return pd.Series(np.nan, index=df.index)
        return _scaled_rank(df[col], date, graded)

    out = df[["slug", "date"]].copy()
    out["Durability"] = rk("durability")
    out["Momentum"] = rk("momentum")
    out["Drawdown"] = blend(rk("drawdown_30"), rk("drawdown_180"), long_share)
    out["Tail risk"] = rk("tail_risk_180")
    out["Volatility"] = blend(100 - rk("vol_30"), 100 - rk("vol_180"), long_share)
    out["Liquidity"] = pd.concat([rk("dollar_volume_30"), rk("turnover_30")], axis=1).mean(axis=1)
    out["Risk-adjusted return"] = rk("risk_adjusted_return")
    out["On-chain health"] = rk("onchain_health")
    out["News tone"] = rk("news_tone")
    out["excluded"] = df["excluded"]
    return out[["slug", "date", *PART_NAMES, "excluded"]]


def extra_parts(onchain: pd.DataFrame, news: pd.DataFrame, days: pd.DataFrame, slugs) -> pd.DataFrame:
    """On-chain health (latest weekly score, carried 21 days) and news tone per (slug, date)."""
    slugs = set(slugs)
    base = days[["slug", "date"]].drop_duplicates().sort_values("date").reset_index(drop=True)

    oc = onchain.copy()
    oc["slug"] = oc["token_id"].map(lambda t: ID_TO_SLUG.get(t, t if t in slugs else None))
    unmatched = oc.loc[oc["slug"].isna(), "token_id"].nunique()
    oc = oc.dropna(subset=["slug"])
    # A placeholder row means "no reading that day": keep it as NaN so it blocks older scores.
    oc["overall"] = oc["overall"].mask((oc[ONCHAIN_SCORES] == 50.0).all(axis=1))
    oc = (oc.groupby(["slug", "score_date"], as_index=False)["overall"].mean()
            .rename(columns={"score_date": "date", "overall": "onchain_health"})
            .sort_values("date"))
    oc["date"] = pd.to_datetime(oc["date"])
    oc["slug"] = oc["slug"].astype(object)
    out = pd.merge_asof(base, oc, on="date", by="slug", tolerance=pd.Timedelta(CARRY_DAYS, unit="D"))

    nw = news.loc[~(news[NEWS_FIELDS] == 0.0).all(axis=1), ["slug", "date", "news_sentiment_7d"]]
    nw = nw.drop_duplicates(["slug", "date"], keep="last").rename(columns={"news_sentiment_7d": "news_tone"})
    nw["date"] = pd.to_datetime(nw["date"])
    nw["slug"] = nw["slug"].astype(object)
    out = pd.merge_asof(out.sort_values("date"), nw.sort_values("date"), on="date", by="slug",
                        tolerance=pd.Timedelta(NEWS_CARRY_DAYS, unit="D"))
    out.attrs["onchain_unmatched"] = int(unmatched)
    return out[["slug", "date", "onchain_health", "news_tone"]]


def core_met(present: pd.DataFrame) -> pd.Series:
    """CORE_RULE on a frame of booleans (True = part present); a missing column counts as absent."""
    def has(*names):
        cols = [present[n] if n in present else pd.Series(False, index=present.index) for n in names]
        return np.logical_or.reduce(cols)

    return has("Durability", "Drawdown") & has("Liquidity") & has("Volatility", "Tail risk")


def grade(ranks: pd.DataFrame, weights: dict) -> pd.DataFrame:
    w = pd.Series({p: float(weights[p]) for p in PART_NAMES if p in weights})
    r = ranks[list(w.index)]
    present = r.notna()
    present_w = present.mul(w, axis=1).sum(axis=1)
    mean = r.fillna(0).mul(w, axis=1).sum(axis=1) / present_w.where(present_w > 0)

    core = core_met(present)
    excluded = ranks["excluded"].astype(bool) if "excluded" in ranks else pd.Series(False, index=r.index)
    status = np.where(excluded, "pegged", np.where(core, "graded", "not_graded"))

    out = ranks[["slug", "date"]].copy()
    out["confidence"] = (present_w / w.sum()).where(~excluded)
    out["status"] = status
    graded_mean = mean.where(out["status"] == "graded")
    g = graded_mean.groupby(out["date"])
    rank, n = g.rank(method="average"), g.transform("count")
    out["grade"] = ((rank - 1) / (n - 1).where(n > 1) * 100).where(n != 1, 50.0).where(graded_mean.notna())
    return out[["slug", "date", "grade", "confidence", "status"]]


def why_sentence(row_ranks: dict) -> str:
    have = [(p, float(row_ranks[p])) for p in PART_NAMES
            if p in row_ranks and pd.notna(row_ranks[p])]
    if not have:
        return ""
    order = sorted(have, key=lambda kv: -kv[1])  # stable: ties keep PART_NAMES order
    strong = [p for p, _ in order[:2]]
    rest = order[2:]
    text = " and ".join(PHRASES[p][0] for p in strong)
    if rest:
        text += f"; {PHRASES[rest[-1][0]][1]} is weak"
    return text[0].upper() + text[1:] + "."


def market_health(parts: pd.DataFrame, graded: pd.DataFrame) -> pd.Series:
    """Per day, the share of graded coins whose drawdown_90 is below -0.5 (trailing data only)."""
    ok = graded.loc[graded["status"] == "graded", ["slug", "date"]]
    df = ok.merge(parts[["slug", "date", "drawdown_90"]], on=["slug", "date"]).dropna(subset=["drawdown_90"])
    return (df["drawdown_90"] < -0.5).groupby(df["date"]).mean()
