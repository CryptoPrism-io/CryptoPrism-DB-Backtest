"""Walk-forward evaluation of grading methods and the win rule (R15).

For each test year Y a method is fitted once on panel rows with date + 180 days
< train_cutoff(Y) = 1 Jan Y (so no label window reaches the test year), then scores the whole
year in one call. Metrics are computed per day, using only rows with a grade and a
known label for that outcome, and the year value is the mean over the days that
have the metric. Stability is the median |percentile-rank change| of coins graded
on two consecutive calendar days.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from prism.grade import day_pct
from prism.methods import LABEL_DAYS

DECILE = 0.10
WIN_YEARS = 6
DAILY_METRICS = [
    "crash_rate_bottom", "crash_rate_top", "death_rate_bottom", "death_rate_top",
    "spearman_grade_vs_fwd_dd", "auc_crash", "auc_death",
]
COLUMNS = ["method", "year", *DAILY_METRICS, "median_daily_rank_change", "n_coins", "n_days"]


def train_cutoff(year: int) -> pd.Timestamp:
    """1 Jan of the test year (R20). The 180-day embargo is applied once, by the training filter."""
    return pd.Timestamp(f"{year}-01-01")


def _known(label: pd.Series) -> pd.Series:
    return label.notna()


def _tail_rates(grade: np.ndarray, label: np.ndarray) -> tuple[float, float]:
    """Label mean in the day's bottom decile (grade <= p10) and top decile (grade >= p90)."""
    lo, hi = np.quantile(grade, DECILE), np.quantile(grade, 1 - DECILE)
    return float(label[grade <= lo].mean()), float(label[grade >= hi].mean())


def _auc(grade: np.ndarray, label: np.ndarray) -> float:
    if label.min() == label.max():
        return np.nan
    return float(roc_auc_score(label, -grade))


def _outcome(day: pd.DataFrame, col: str) -> tuple[float, float, float]:
    """(rate_bottom, rate_top, auc) for one boolean label on one day; NaN when no usable rows."""
    d = day[day["grade"].notna() & _known(day[col])]
    if d.empty:
        return np.nan, np.nan, np.nan
    grade, label = d["grade"].to_numpy(float), d[col].astype(float).to_numpy()
    return (*_tail_rates(grade, label), _auc(grade, label))


def _daily(day: pd.DataFrame) -> dict:
    cb, ct, ac = _outcome(day, "crash")
    db, dt, ad = _outcome(day, "death_180")
    d = day[day["grade"].notna() & day["fwd_max_drawdown_90"].notna()]
    rho = d["grade"].rank().corr(d["fwd_max_drawdown_90"].rank()) if len(d) > 2 else np.nan
    return {
        "crash_rate_bottom": cb, "crash_rate_top": ct,
        "death_rate_bottom": db, "death_rate_top": dt,
        "spearman_grade_vs_fwd_dd": rho, "auc_crash": ac, "auc_death": ad,
    }


def _median_rank_change(graded: pd.DataFrame) -> float:
    """Median |pct rank today - pct rank yesterday| over coins graded on consecutive days."""
    g = graded.assign(pct=day_pct(graded["grade"], graded["date"]))[["slug", "date", "pct"]]
    prev = g.assign(date=g["date"] + pd.Timedelta(days=1)).rename(columns={"pct": "prev"})
    pairs = g.merge(prev, on=["slug", "date"])
    return float((pairs["pct"] - pairs["prev"]).abs().median()) if len(pairs) else np.nan


def _year_row(name: str, year: int, scored: pd.DataFrame) -> dict:
    graded = scored[scored["grade"].notna()]
    daily = pd.DataFrame([_daily(day) for _, day in scored.groupby("date")], columns=DAILY_METRICS)
    row = {"method": name, "year": year, **daily.mean(skipna=True).to_dict()}
    row["median_daily_rank_change"] = _median_rank_change(graded)
    row["n_coins"] = int(graded["slug"].nunique())
    row["n_days"] = int(graded.loc[_known(graded["crash"]), "date"].nunique())
    return row


def walk_forward(panel: pd.DataFrame, methods, years=range(2018, 2027)) -> pd.DataFrame:
    """One row per (method, year). Each method is fitted once per year, on the same panel."""
    labels = panel[["slug", "date", "crash", "death_180", "fwd_max_drawdown_90"]]
    rows = []
    for year in years:
        cutoff = train_cutoff(year)
        train = panel[panel["date"] + pd.Timedelta(days=LABEL_DAYS) < cutoff].copy()
        train.attrs["cutoff"] = cutoff
        if train.empty and any(getattr(m, "needs_training", True) for m in methods):
            raise ValueError(f"no training rows for test year {year}: every row has date + "
                             f"{LABEL_DAYS} days >= {cutoff.date()}")
        test = panel[panel["date"].dt.year == year]
        for method in methods:
            method.fit(train)
            out = method.score(test)[["slug", "date", "grade"]]
            scored = out.merge(labels, on=["slug", "date"], how="left")
            rows.append(_year_row(method.name, year, scored))
    return pd.DataFrame(rows, columns=COLUMNS)


def _beaten(m: pd.DataFrame, b: pd.DataFrame, col: str) -> int:
    both = m[["year", col]].merge(b[["year", col]], on="year", suffixes=("_m", "_b")).dropna()
    return int((both[f"{col}_m"] > both[f"{col}_b"]).sum())


def wins(results: pd.DataFrame, method: str, baseline: str = "M0") -> dict:
    """Win = beats the baseline's AUC in >= 6 years on both outcomes, and is at least as stable."""
    m = results[results["method"] == method]
    b = results[results["method"] == baseline]
    crash, death = _beaten(m, b, "auc_crash"), _beaten(m, b, "auc_death")
    stable = bool(m["median_daily_rank_change"].median() <= b["median_daily_rank_change"].median())
    return {
        "years_beaten_crash": crash, "years_beaten_death": death, "stable": stable,
        "wins": bool(crash >= WIN_YEARS and death >= WIN_YEARS and stable),
    }
