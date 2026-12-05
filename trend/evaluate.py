"""Evaluation of the rebuilt reads on common coin-days, and the win rule.

Every column of one read (its candidates, its two baselines and base_return) is scored only on
the coin-days where all of them and that horizon's label(s) are known, so the comparison is fair.
Spearman and decile spread (median top minus median bottom) are computed per day (days with
fewer than MIN_COINS coins are skipped) and averaged per year. Median rank change is pooled over all requested years on the
read's 14-day common coin-days, so one value per (read, column) repeats on every row.
"""
import numpy as np
import pandas as pd

from prism.evaluate import DECILE, WIN_YEARS, median_rank_change

HORIZONS = (14, 28)
MIN_COINS = 10
MARGIN = 0.01
_EPS = 1e-12  # so a difference of exactly MARGIN is not lost to float rounding

# read -> (candidates, Spearman baselines, label kind, sign)
READS = {
    "trend": (["trend_a", "trend_b", "trend_c"], ["base_return", "base_dmv_momentum"], "fwd_rel", +1),
    "quality": (["quality"], ["base_vol", "base_dmv_durability"], "fwd_dip_vol", +1),
    "rar": (["rar_a", "rar_b", "rar_c"], ["base_return", "base_dmv_valuation"], "fwd_rel", +1),
}
SIMPLICITY = {
    "trend": ["trend_c", "trend_a", "trend_b"],
    "quality": ["quality"],
    "rar": ["rar_a", "rar_c", "rar_b"],
}
STABILITY_BASELINE = "base_return"
FALLBACK = {"trend": "base_return", "quality": "base_vol", "rar": "base_return"}
TABLE_COLUMNS = ["read", "column", "horizon", "year", "spearman", "decile_spread",
                 "median_rank_change", "n_coin_days"]


def _columns(read: str) -> list[str]:
    cands, bases, *_ = READS[read]
    return list(dict.fromkeys([*cands, *bases, STABILITY_BASELINE]))


def _labels(read: str, h: int) -> list[str]:
    return [f"fwd_dip_{h}", f"fwd_vol_{h}"] if READS[read][2] == "fwd_dip_vol" else [f"fwd_rel_{h}"]


def _big_days(date: pd.Series) -> pd.Series:
    return date.map(date.value_counts()) >= MIN_COINS


def _daily_spearman(date: pd.Series, x: pd.Series, y: pd.Series) -> pd.Series:
    """Spearman of x and y per date (Pearson of average ranks within the day)."""
    keep = _big_days(date)
    date, x, y = date[keep], x[keep], y[keep]
    rx, ry = x.groupby(date).rank(), y.groupby(date).rank()
    dx = rx - rx.groupby(date).transform("mean")
    dy = ry - ry.groupby(date).transform("mean")
    cov = (dx * dy).groupby(date).sum()
    var = (dx * dx).groupby(date).sum() * (dy * dy).groupby(date).sum()
    return cov / np.sqrt(var.where(var > 0))


def _daily_decile_spread(date: pd.Series, x: pd.Series, label: pd.Series) -> pd.Series:
    """Median label of the day's top decile by x (x >= p90) minus that of its bottom decile
    (x <= p10). Medians, so one bad price cannot dominate a decile."""
    keep = _big_days(date)
    date, x, label = date[keep], x[keep], label[keep]
    lo = date.map(x.groupby(date).quantile(DECILE))
    hi = date.map(x.groupby(date).quantile(1 - DECILE))
    top = label[x >= hi].groupby(date[x >= hi]).median()
    bottom = label[x <= lo].groupby(date[x <= lo]).median()
    return top - bottom


def _score(read: str, h: int, d: pd.DataFrame, col: str) -> tuple[pd.Series, pd.Series]:
    """(daily Spearman, daily decile spread); higher is better for every read."""
    if READS[read][2] == "fwd_dip_vol":
        dip, vol = d[f"fwd_dip_{h}"], d[f"fwd_vol_{h}"]
        rho = (_daily_spearman(d["date"], d[col], dip) + _daily_spearman(d["date"], d[col], -vol)) / 2
        return rho, _daily_decile_spread(d["date"], d[col], dip)
    rel = d[f"fwd_rel_{h}"]
    return _daily_spearman(d["date"], d[col], rel), _daily_decile_spread(d["date"], d[col], rel)


def _common(df: pd.DataFrame, read: str, h: int) -> pd.DataFrame:
    return df.dropna(subset=[*_columns(read), *_labels(read, h)])


def _rank_change(d: pd.DataFrame, col: str) -> float:
    if d.empty:
        return np.nan
    return median_rank_change(d[["slug", "date"]].assign(grade=d[col]))


def year_table(reads_df: pd.DataFrame, labels_df: pd.DataFrame, years) -> pd.DataFrame:
    """One row per (read, column, horizon, year), every read on its own common coin-days."""
    years = list(years)
    df = reads_df.merge(labels_df, on=["slug", "date"], how="inner")
    df = df[df["date"].dt.year.isin(years)]
    rows = []
    for read in READS:
        stable_on = _common(df, read, HORIZONS[0])
        for col in _columns(read):
            mrc = _rank_change(stable_on, col)
            for h in HORIZONS:
                d = _common(df, read, h)
                rho, spread = _score(read, h, d, col)
                rho_y = rho.groupby(rho.index.year).mean()
                spread_y = spread.groupby(spread.index.year).mean()
                n_y = d["date"].dt.year.value_counts()
                for y in years:
                    rows.append(dict(read=read, column=col, horizon=h, year=y,
                                     spearman=rho_y.get(y, np.nan),
                                     decile_spread=spread_y.get(y, np.nan),
                                     median_rank_change=mrc, n_coin_days=int(n_y.get(y, 0))))
    return pd.DataFrame(rows, columns=TABLE_COLUMNS)


def _yearly(t: pd.DataFrame, col: str, h: int) -> pd.Series:
    return t[(t["column"] == col) & (t["horizon"] == h)].set_index("year")["spearman"]


def _years_above(t: pd.DataFrame, a: str, b: str, h: int, margin: float = 0.0) -> int:
    """Years where a's Spearman beats b's (strictly, or by at least `margin` when given)."""
    both = pd.concat([_yearly(t, a, h), _yearly(t, b, h)], axis=1, join="inner").dropna()
    diff = both.iloc[:, 0] - both.iloc[:, 1]
    return int((diff >= margin - _EPS).sum() if margin else (diff > 0).sum())


def _rank_change_of(t: pd.DataFrame, col: str) -> float:
    return t.loc[t["column"] == col, "median_rank_change"].median()


def _detail(t: pd.DataFrame, read: str, cand: str) -> dict:
    _, bases, *_ = READS[read]
    beaten = {b: {h: _years_above(t, cand, b, h) for h in HORIZONS} for b in bases}
    mine, base = _rank_change_of(t, cand), _rank_change_of(t, STABILITY_BASELINE)
    stable = bool(mine < base) if pd.notna(mine) and pd.notna(base) else False
    wins = stable and all(n >= WIN_YEARS for per_h in beaten.values() for n in per_h.values())
    return {
        "years_beaten": beaten,
        "mean_spearman": {h: float(_yearly(t, cand, h).mean()) for h in HORIZONS},
        "median_rank_change": float(mine),
        "stable": stable,
        "wins": wins,
    }


def _choose(t: pd.DataFrame, winners: list[str], detail: dict) -> str:
    simplest = winners[0]
    clear = [w for w in winners[1:]
             if all(_years_above(t, w, simplest, h, MARGIN) >= WIN_YEARS for h in HORIZONS)]
    if not clear:
        return simplest
    return max(clear, key=lambda w: np.mean(list(detail[w]["mean_spearman"].values())))


def verdict(table: pd.DataFrame) -> dict:
    """Per read: winners (simplest first), the chosen column, and whether it fell back."""
    out = {}
    for read in READS:
        t = table[table["read"] == read]
        detail = {c: _detail(t, read, c) for c in SIMPLICITY[read]}
        winners = [c for c in SIMPLICITY[read] if detail[c]["wins"]]
        out[read] = {
            "winners": winners,
            "chosen": _choose(t, winners, detail) if winners else FALLBACK[read],
            "fallback": not winners,
            "detail": detail,
        }
    return out
