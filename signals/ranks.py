"""Signals v2 candidate rankings: reorder the coins a rule fires on, without changing which coins fire.

Every score on day t uses raw data dated <= t (Ruling P1). Higher score = picked first. A fired coin
with no score stays a candidate and goes to the back of the queue (ties by slug, as in sim).
"""
import warnings

import numpy as np
import pandas as pd

from signals.features import _minp
from signals.rules import _grades

RANKS = ("rs126", "bo_atr", "grade", "volsurge", "combo")
LABELS = {
    "rs126": "(1) relative strength vs BTC, 126 days",
    "bo_atr": "(2) breakout strength: ATRs above the 55-day high",
    "grade": "(3) Prism grade, safest first",
    "volsurge": "(4) volume surge: 5-day vs 50-day median volume (USD)",
    "combo": "(5) combined: mean within-day rank of 1, 2 and 4",
}
COMBO = ("rs126", "bo_atr", "volsurge")
BACK = -1e12
SHUFFLE = "shuffle"  # "shuffle<seed>": a random order of the fired coins, the control for any ranking


def _median(x: pd.DataFrame, n: int) -> pd.DataFrame:
    return x.rolling(n, min_periods=_minp(n)).median()


def score(feat, inp, rank: str, like: pd.DataFrame) -> pd.DataFrame:
    """Raw score per coin and day, higher = better."""
    close = inp.close.reindex(index=like.index, columns=like.columns)
    if rank == "rs126":
        s = feat["rs_btc126"]
    elif rank == "bo_atr":
        s = (close - feat["hi55"]) / feat["atr14"].where(feat["atr14"] > 0)
    elif rank == "grade":
        s = _grades(inp, like)
    elif rank == "volsurge":
        # volume is already USD (signals.data.dollar_volume): no close weighting
        vol = inp.volume.reindex(index=like.index, columns=like.columns).where(close.notna())
        s = _median(vol, 5) / _median(vol, 50).where(lambda m: m > 0)
    elif rank.startswith(SHUFFLE):
        rng = np.random.default_rng(int(rank[len(SHUFFLE):]))
        s = pd.DataFrame(rng.random(like.shape), index=like.index, columns=like.columns)
    else:
        raise ValueError(f"unknown rank {rank!r}")
    return s.reindex(index=like.index, columns=like.columns).replace([np.inf, -np.inf], np.nan)


def rescore(feat, inp, strength: pd.DataFrame, rank: str) -> pd.DataFrame:
    """Same NaN pattern as strength (same coins fire), new order."""
    fired = strength.notna()
    if rank == "combo":
        # within-day pct rank among the fired coins; a missing part is skipped in the mean
        parts = [score(feat, inp, r, strength).where(fired).rank(axis=1, pct=True) for r in COMBO]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # a coin with every part missing
            mean = np.nanmean(np.stack([p.to_numpy() for p in parts]), axis=0)
        s = pd.DataFrame(mean,
                         index=strength.index, columns=strength.columns)
    else:
        s = score(feat, inp, rank, strength)
    return s.where(s.notna(), BACK).where(fired)
