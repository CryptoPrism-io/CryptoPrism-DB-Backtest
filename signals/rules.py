"""Market regimes, entry rules (long and short) and the risk filter.

Every value on day t uses features and raw prices dated <= t (Ruling P1: never cleaned prices).
A day whose regime input is NaN is not bull and has 0 slots: no trading that day.
"""
import numpy as np
import pandas as pd

from signals.features import _minp

SLOTS = 10
KINDS = ("R", "B", "P", "S")
SHORT_GRADE = 30.0
SHORT_DD = -0.20
ATR_MEDIAN_DAYS = 90


def regime(feat, kind: str) -> pd.DataFrame:
    btc = feat["btc"]
    slots = pd.Series(SLOTS, index=btc.index)
    if kind in ("A", "B"):
        bull = btc["btc_close"] > btc["btc_ma200"]
        valid = btc[["btc_close", "btc_ma200"]].notna().all(axis=1)
        if kind == "B":
            slots = slots.where(~(btc["btc_vol30"] > btc["btc_vol30_p80"]), SLOTS // 2)
            valid &= btc[["btc_vol30", "btc_vol30_p80"]].notna().all(axis=1)
    elif kind == "C":
        breadth = feat["breadth50"].reindex(btc.index)
        bull = breadth >= 0.5
        valid = breadth.notna()
    else:
        raise ValueError(f"unknown regime kind {kind!r}")
    return pd.DataFrame({"bull": bull & valid, "slots": slots.where(valid, 0).astype(int)})


def _grades(inp, like: pd.DataFrame) -> pd.DataFrame:
    g = inp.grades.drop_duplicates(["date", "slug"], keep="last")
    g = g.pivot(index="date", columns="slug", values="grade")
    return g.reindex(index=like.index, columns=like.columns).astype(float)


def _allowed(inp, like: pd.DataFrame, side: str) -> pd.DataFrame:
    def b(df):
        return df.reindex(index=like.index, columns=like.columns).fillna(False).astype(bool)
    ok = b(inp.universe) & ~b(inp.raw_jump)
    return ok & b(inp.shortable) if side == "short" else ok


def _decile(rs: pd.DataFrame, members: pd.DataFrame, top: bool) -> pd.DataFrame:
    rs = rs.where(members)
    if top:
        return rs.ge(rs.quantile(0.9, axis=1), axis=0)
    return rs.le(rs.quantile(0.1, axis=1), axis=0)


def _raw(feat, inp, kind: str, side: str) -> pd.DataFrame:
    """Strength where the rule fires, NaN elsewhere, before masks and the risk filter."""
    close = inp.close.reindex(index=feat["ma50"].index, columns=feat["ma50"].columns)
    long = side == "long"
    if kind == "R":
        r10, r63 = feat["ret10"], feat["ret63"]
        if long:
            return (-r10).where((r10 <= -0.10) & (r63 > 0) & (close > feat["ma200"]))
        return r10.where((r10 >= 0.15) & (r63 < 0) & (close < feat["ma200"]))
    if kind == "B":
        vr = feat["vol_ratio"]
        if long:
            atr_pct = feat["atr14"] / close
            med = atr_pct.rolling(ATR_MEDIAN_DAYS, min_periods=_minp(ATR_MEDIAN_DAYS)).median()
            return vr.where((close > feat["hi55"]) & (vr >= 1.5) & (atr_pct <= med))
        return vr.where((close < feat["lo55"]) & (vr >= 1.5))
    if kind == "P":
        r63, r5, prev = feat["ret63"], feat["ret5"], close.shift(1)
        if long:
            return r63.where((r63 > 0) & (close > feat["ma50"]) & (r5 <= -0.05) & (close > prev))
        return (-r63).where((r63 < 0) & (close < feat["ma50"]) & (r5 >= 0.05) & (close < prev))
    if kind == "S":
        rs = feat["rs_btc126"]
        members = inp.universe.reindex(index=rs.index, columns=rs.columns).fillna(False).astype(bool)
        if long:
            return rs.where(_decile(rs, members, True) & (close > feat["ma50"]))
        return (-rs).where(_decile(rs, members, False) & (close < feat["ma50"]))
    raise ValueError(f"unknown entry kind {kind!r}")


def eligible(feat, inp, side: str, risk_floor, like: pd.DataFrame | None = None) -> pd.DataFrame:
    """Every non-signal gate on an entry: universe, raw_jump, shortable, the long floor, the short filter."""
    like = feat["ma50"] if like is None else like
    ok = _allowed(inp, like, side)
    grade = _grades(inp, like)
    if side == "long":
        if risk_floor is not None:
            ok &= grade >= risk_floor
    else:
        ok &= (feat["dd90"].reindex_like(like) <= SHORT_DD) | (grade < SHORT_GRADE)
    return ok


def _single(feat, inp, kind: str, side: str, risk_floor) -> pd.DataFrame:
    s = _raw(feat, inp, kind, side)
    return s.where(eligible(feat, inp, side, risk_floor, s))


def entries(feat, inp, kind: str, side: str, risk_floor: float | None) -> pd.DataFrame:
    if side not in ("long", "short"):
        raise ValueError(f"unknown side {side!r}")
    if kind != "ALL":
        return _single(feat, inp, kind, side, risk_floor)
    # pct rank is rank / count, so a lone signal scores 1.0
    ranked = [_single(feat, inp, k, side, risk_floor).rank(axis=1, pct=True) for k in KINDS]
    return pd.DataFrame(np.fmax.reduce([r.to_numpy() for r in ranked]),
                        index=ranked[0].index, columns=ranked[0].columns)
