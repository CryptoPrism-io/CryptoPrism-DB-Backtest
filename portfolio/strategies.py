"""Weight schedules: {rebalance_date: Series(weights by slug, sum 1)}. Decisions use day t data only."""
import numpy as np
import pandas as pd

N = 25
TOP_MCAP = 10


def rebalance_days(first: pd.Timestamp, last: pd.Timestamp) -> list[pd.Timestamp]:
    first, last = pd.Timestamp(first), pd.Timestamp(last)
    return list(pd.date_range(first, last, freq="7D"))


def _day(grades: pd.DataFrame, t) -> pd.DataFrame:
    d = grades[grades["date"] == t]
    return d.sort_values("slug").reset_index(drop=True)


def _equal(slugs) -> pd.Series:
    return pd.Series(1.0 / len(slugs), index=list(slugs))


def _top(d: pd.DataFrame, n: int, ascending: bool) -> pd.DataFrame:
    # stable sort on slug-sorted frame: ties keep slug ascending
    return d.sort_values("grade", ascending=ascending, kind="stable").head(n)


def b1(days) -> dict:
    return {days[0]: pd.Series({"bitcoin": 1.0})} if len(days) else {}


def b2(days) -> dict:
    return {t: pd.Series({"bitcoin": 0.6, "ethereum": 0.4}) for t in days}


def _mcap_top(grades, mcap, t) -> pd.Series:
    d = _day(grades, t)
    if d.empty or t not in mcap.index:
        return pd.Series(dtype=float)
    m = mcap.loc[t].reindex(d["slug"]).dropna()
    m = m[m > 0]
    # sort by slug first so equal caps tie by slug ascending
    m = m.sort_index().sort_values(ascending=False, kind="stable")
    return m.head(TOP_MCAP)


def b3(days, grades, mcap) -> dict:
    out = {}
    for t in days:
        m = _mcap_top(grades, mcap, t)
        if len(m):
            out[t] = _equal(m.index)
    return out


def b4(days, grades, mcap) -> dict:
    out = {}
    for t in days:
        m = _mcap_top(grades, mcap, t)
        if len(m):
            out[t] = m / m.sum()
    return out


def _p1_day(grades, t):
    d = _day(grades, t)
    return None if d.empty else _top(d, N, ascending=False)


def p1_picks(grades, t) -> list[str]:
    """P1's picks on day t: top 25 by grade, ties by slug ascending."""
    top = _p1_day(grades, t)
    return [] if top is None else top["slug"].tolist()


def p1(days, grades) -> dict:
    out = {}
    for t in days:
        top = _p1_day(grades, t)
        if top is not None:
            out[t] = _equal(top["slug"])
    return out


def p2(days, grades) -> dict:
    out = {}
    for t in days:
        top = _p1_day(grades, t)
        if top is None:
            continue
        g = top.set_index("slug")["grade"].astype(float)
        out[t] = g / g.sum() if g.sum() > 0 else _equal(g.index)
    return out


def p4(days, grades) -> dict:
    out, seen = {}, set()
    for t in days:
        if t.year in seen:
            continue
        seen.add(t.year)
        top = _p1_day(grades, t)
        if top is not None:
            out[t] = _equal(top["slug"])
    return out


def c1(days, grades) -> dict:
    out = {}
    for t in days:
        d = _day(grades, t)
        if not d.empty:
            out[t] = _equal(_top(d, N, ascending=True)["slug"])
    return out


def c2(days, grades, seed: int) -> dict:
    rng = np.random.default_rng(seed)
    out = {}
    for t in days:
        slugs = _day(grades, t)["slug"].tolist()
        if not slugs:
            continue
        pick = rng.choice(slugs, size=min(N, len(slugs)), replace=False)
        out[t] = _equal(sorted(pick))
    return out


def pick_counts(schedule: dict) -> pd.Series:
    return pd.Series({t: len(w) for t, w in schedule.items()}, dtype=int)
