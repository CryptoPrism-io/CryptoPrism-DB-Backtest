"""Performance metrics per portfolio and year, and the owner's three-part bar."""

import numpy as np
import pandas as pd

DAYS = 365
TEST_YEARS = list(range(2018, 2027))
PARTIAL_YEARS = {2026}
COLUMNS = ["cagr", "vol", "sharpe", "sortino", "max_dd", "calmar",
           "worst_week", "longest_underwater_days", "turnover"]
# direction in which a metric is better, for c2_rank
_SAFER_IS_LOWER = {"vol": True, "max_dd": False, "sharpe": False, "cagr": False}


def _returns(equity: pd.DataFrame) -> pd.Series:
    if "ret" in equity:
        return equity["ret"].astype(float)
    return equity["equity"].pct_change().fillna(0.0)


def metrics(equity: pd.DataFrame) -> dict:
    ret = _returns(equity)
    r = ret.to_numpy()
    # one path for every metric: starts at 1.0 before the first return
    path = np.concatenate([[1.0], np.cumprod(1.0 + r)])
    eq = pd.Series(path)
    nan = float("nan")

    std = r.std(ddof=1) if len(r) >= 2 else nan
    if len(r) >= 2 and std > 1e-12:
        vol = std * np.sqrt(DAYS)
        sharpe = r.mean() / std * np.sqrt(DAYS)
    else:
        vol = 0.0 if len(r) >= 2 else nan
        sharpe = nan
    dd_dev = np.sqrt(np.mean(np.minimum(r, 0.0) ** 2)) if len(r) else 0.0
    sortino = r.mean() / dd_dev * np.sqrt(DAYS) if len(r) and dd_dev > 1e-12 else nan

    peak = eq.cummax()
    below = (eq < peak).to_numpy()
    max_dd = float((eq / peak - 1.0).min()) if len(eq) else nan
    run = longest = 0
    for b in below:
        run = run + 1 if b else 0
        longest = max(longest, run)

    days = (ret.index[-1] - ret.index[0]).days + 1 if len(ret) else 0
    if days > 0 and eq.iloc[-1] > 0:
        cagr = float(eq.iloc[-1] ** (DAYS / days) - 1.0)
    else:
        cagr = nan
    calmar = cagr / abs(max_dd) if max_dd < 0 and not np.isnan(cagr) else nan

    if len(r) >= 7:
        week = (1.0 + pd.Series(r)).rolling(7).apply(np.prod, raw=True) - 1.0
        worst_week = float(week.min())
    else:
        worst_week = nan

    turnover = float(equity["turnover"].sum()) if "turnover" in equity else nan
    return {
        "cagr": cagr, "vol": float(vol), "sharpe": float(sharpe), "sortino": float(sortino),
        "max_dd": max_dd, "calmar": float(calmar), "worst_week": worst_week,
        "longest_underwater_days": int(longest), "turnover": turnover,
    }


def year_table(results: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for name, df in results.items():
        df = df.sort_index()
        rows.append({"portfolio": name, "year": "all", "partial": False, **metrics(df)})
        for y in sorted(set(df.index.year)):
            if y not in TEST_YEARS:
                continue
            rows.append({"portfolio": name, "year": y, "partial": y in PARTIAL_YEARS,
                         **metrics(df[df.index.year == y])})
    return pd.DataFrame(rows, columns=["portfolio", "year", "partial", *COLUMNS])


def _val(table: pd.DataFrame, name: str, year, col: str) -> float:
    sel = table[(table["portfolio"] == name) & (table["year"].astype(str) == str(year))]
    return float(sel[col].iloc[0]) if len(sel) else float("nan")


def _c2_median(table: pd.DataFrame, c2_names: list[str], year, col: str) -> float:
    sel = table[table["portfolio"].isin(c2_names) & (table["year"].astype(str) == str(year))]
    return float(sel[col].median()) if len(sel) else float("nan")


def bar(table: pd.DataFrame, c2_names: list[str]) -> dict:
    years = [y for y in TEST_YEARS if ((table["portfolio"] == "P1") & (table["year"].astype(str) == str(y))).any()]

    t1_years, detail1 = [], {}
    for y in years:
        p_dd, p_vol = _val(table, "P1", y, "max_dd"), _val(table, "P1", y, "vol")
        b_dd, b_vol = _val(table, "B3", y, "max_dd"), _val(table, "B3", y, "vol")
        c_dd, c_vol = _c2_median(table, c2_names, y, "max_dd"), _c2_median(table, c2_names, y, "vol")
        ok = bool(p_dd > b_dd and p_vol < b_vol and p_dd > c_dd and p_vol < c_vol)  # NaN -> False
        detail1[y] = {"P1_max_dd": p_dd, "P1_vol": p_vol, "B3_max_dd": b_dd, "B3_vol": b_vol,
                      "C2_median_max_dd": c_dd, "C2_median_vol": c_vol, "pass": ok}
        if ok:
            t1_years.append(y)
    t1 = len(t1_years) >= 6

    p_sh, b_sh = _val(table, "P1", "all", "sharpe"), _val(table, "B3", "all", "sharpe")
    t2 = bool(p_sh >= b_sh)

    t3_years = [y for y in years
                if _val(table, "C1", y, "max_dd") < _val(table, "P1", y, "max_dd")]
    c1_all, p_all = _val(table, "C1", "all", "max_dd"), _val(table, "P1", "all", "max_dd")
    t3_whole = bool(c1_all < p_all)
    t3 = len(t3_years) >= 6 and t3_whole

    passes = int(t1) + int(t2) + int(t3)
    verdict = "yes" if passes == 3 else "partly" if passes >= 1 else "no"
    return {
        "test1": {"pass": t1, "years_passed": t1_years, "n_years": len(t1_years), "detail": detail1},
        "test2": {"pass": t2, "P1_sharpe": p_sh, "B3_sharpe": b_sh},
        "test3": {"pass": t3, "years_passed": t3_years, "n_years": len(t3_years),
                  "whole_period_pass": t3_whole, "C1_max_dd": c1_all, "P1_max_dd": p_all},
        "passes": passes,
        "verdict": verdict,
    }


def c2_rank(table: pd.DataFrame, c2_names: list[str], name: str = "P1") -> dict:
    """Per period and metric: share of C2 runs that `name` beats (safer for vol and max_dd)."""
    out = {}
    for period in table["year"].drop_duplicates():
        out[period] = {}
        for col, lower in _SAFER_IS_LOWER.items():
            if col not in table:
                continue
            mine = _val(table, name, period, col)
            sel = table[table["portfolio"].isin(c2_names) & (table["year"].astype(str) == str(period))]
            vals = sel[col].dropna().to_numpy()
            if np.isnan(mine) or len(vals) == 0:
                out[period][col] = float("nan")
            else:
                out[period][col] = float(((mine < vals) if lower else (mine > vals)).mean())
    return out
