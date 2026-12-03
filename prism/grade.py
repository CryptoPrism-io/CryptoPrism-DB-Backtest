"""Daily Prism grade: part ranks, weighted grade, confidence, why sentence, market health.

Every rank is a daily 0..100 percentile among rankable coins (not excluded, not too
thin, not too new), higher = healthier. A missing part is skipped, never counted as zero.

Gradability is decided in one place, `gradable` (R13, R19, R21, R22): a row is graded
only when it is not excluded, its trailing 30-day median daily volume is at least
VOLUME_FLOOR_USD (`too_thin`), it has at least MIN_HISTORY_DAYS of OHLCV history
(`too_new`), and the core rule holds over all PART_NAMES. grade() and every method use it.
"""
import numpy as np
import pandas as pd

from prism.labels import VOLUME_FLOOR_USD

PART_NAMES = [
    "Durability", "Momentum", "Drawdown", "Tail risk", "Volatility",
    "Liquidity", "Risk-adjusted return", "On-chain health", "News tone",
]
CORE_RULE = "(Durability or Drawdown) and Liquidity and (Volatility or Tail risk)"

MIN_HISTORY_DAYS = 30  # R21: days since the coin's first OHLCV row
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


def day_pct(values: pd.Series, date: pd.Series) -> pd.Series:
    """Per-day percentile 0..100 ((rank - 1) / (n - 1) * 100, average ties); a lone value gets 50."""
    g = values.groupby(date)
    rank, n = g.rank(method="average"), g.transform("count")
    return ((rank - 1) / (n - 1).where(n > 1) * 100).where(n != 1, 50.0).where(values.notna())


def _flag(df: pd.DataFrame, col: str) -> pd.Series:
    return df[col].astype(bool) if col in df else pd.Series(False, index=df.index)


def gradable(df: pd.DataFrame) -> pd.Series:
    """The one gradability rule. Missing flag columns count as passing; a frame with no
    PART_NAMES columns at all (M0's bare input) skips the core rule; otherwise a missing
    part column counts as absent."""
    ok = ~_flag(df, "excluded") & ~_flag(df, "too_thin") & ~_flag(df, "too_new")
    if any(p in df for p in PART_NAMES):
        ok &= core_met(df.reindex(columns=PART_NAMES).notna())
    return ok


def part_ranks(parts: pd.DataFrame, universe: pd.DataFrame, long_share: float = 0.67) -> pd.DataFrame:
    """PART_NAMES ranks plus `excluded`, `too_thin` and `too_new`. Every (slug, date) must be in `universe`."""
    df = parts.merge(universe[["slug", "date", "excluded"]], on=["slug", "date"], how="left")
    missing = df["excluded"].isna()
    if missing.any():
        raise ValueError(f"{int(missing.sum())} part rows are missing from the universe")
    df["excluded"] = df["excluded"].astype(bool)
    # R19: under the death floor on day t; NaN volume (under 20 rows, R21) leaves Liquidity empty instead.
    df["too_thin"] = (df["dollar_volume_30"] < VOLUME_FLOOR_USD) if "dollar_volume_30" in df else False
    df["too_new"] = (df["history_days"] < MIN_HISTORY_DAYS) if "history_days" in df else False
    rankable, date = ~(df["excluded"] | df["too_thin"] | df["too_new"]), df["date"]

    def rk(col: str) -> pd.Series:
        if col not in df:
            return pd.Series(np.nan, index=df.index)
        return day_pct(df[col].where(rankable), date)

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
    out["too_thin"] = df["too_thin"].astype(bool)
    out["too_new"] = df["too_new"].astype(bool)
    return out[["slug", "date", *PART_NAMES, "excluded", "too_thin", "too_new"]]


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


def _reason(ranks: pd.DataFrame) -> pd.Series:
    """Why a row is not graded ("" when it is); the first failing check wins."""
    core = core_met(ranks.reindex(columns=PART_NAMES).notna())
    return pd.Series(np.select(
        [_flag(ranks, "excluded"), _flag(ranks, "too_thin"), _flag(ranks, "too_new"), ~core],
        ["pegged", "too thin to trade", f"under {MIN_HISTORY_DAYS} days of history", "core parts missing"],
        default="",
    ), index=ranks.index)


def grade(ranks: pd.DataFrame, weights: dict) -> pd.DataFrame:
    """Weighted mean of the weighted parts, re-ranked 0..100 per day among graded rows.

    Which rows are graded never depends on the weights (R22): presence and the core
    rule read every PART_NAMES column, through `gradable`.
    """
    w = pd.Series({p: float(weights[p]) for p in PART_NAMES if p in weights})
    r = ranks.reindex(columns=list(w.index))
    present_w = r.notna().mul(w, axis=1).sum(axis=1)
    mean = r.fillna(0).mul(w, axis=1).sum(axis=1) / present_w.where(present_w > 0)

    excluded = _flag(ranks, "excluded")
    ok = gradable(ranks)
    out = ranks[["slug", "date"]].copy()
    out["confidence"] = (present_w / w.sum()).where(~excluded)
    out["status"] = np.where(excluded, "pegged", np.where(ok, "graded", "not_graded"))
    out["reason"] = _reason(ranks)
    out["grade"] = day_pct(mean.where(ok), out["date"])
    return out[["slug", "date", "grade", "confidence", "status", "reason"]]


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
