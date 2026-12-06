"""Research only: does a "steady slide" penalty help the Prism Score? The live score is not changed.

A coin in a slow, calm decline has low volatility, and Volatility carries 50 of the 100 points, so it
can climb to the top while it falls. Three candidates are tested against today's 30/50/10/10:

- a: a new part, Trend damage, at 10 points taken from Volatility (30/40/10/10 + 10);
- b: the same part at 20 points taken from Volatility (30/30/10/10 + 20);
- c: no new part, Drawdown 10 -> 25 and Volatility 50 -> 35.

Trend damage is how far below its 90-day high a coin has sat, on average, over the last 30 days and
over the last 180 days (drawdown_90 from prism.features.price_parts; trailing means need 20 and 120
rows, like vol_30 and vol_180). Each mean is ranked per day among rankable coins with
prism.grade.day_pct, and the two ranks are blended with prism.grade.blend at long_share 0.5, the
same way Drawdown and Volatility are built. Higher rank = less damage = healthier.

The new part goes through the existing grade() by adding its name to PART_NAMES for the duration
of a `with trend_damage_part():` block. Gradability does not change (the core rule names its parts).

Three bars, all on data/portfolio/panel_fixed_0.5.parquet (the panel production equals):
1. walk-forward AUC (prism.evaluate.walk_forward, M2Fixed, wins vs M0), 2018-2026;
2. the portfolio bar of run2-fixed-rules (clean prices, cost 0.2%, P1 top 25, B3, C1, 200 C2);
3. the slide check over the last 100 days of data.

Run: .venv-prism/bin/python -m prism.slide_penalty   (writes reports/prism/slide-penalty/)
"""
import contextlib
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio import strategies as s
from portfolio.data import clean_prices, daily_grades
from portfolio.metrics import bar, year_table
from portfolio.run import C2_SEEDS, COST, START, c2_name, run_all
from prism import grade as grade_mod
from prism.evaluate import walk_forward, wins
from prism.features import price_parts
from prism.grade import PART_NAMES, blend, day_pct, grade
from prism.methods import M0Baseline, M2Fixed
from prism.research import load_ohlcv

LONG_SHARE = 0.5
TD = "Trend damage"
TD_WINDOWS = {"30D": 20, "180D": 120}  # window -> min rows, as vol_30 / vol_180

# Read-only inputs. The worktree links the main checkout's data folder as data/data.
DATA = Path("data/data") if Path("data/data/prism").exists() else Path("data")
PANEL = DATA / "portfolio/panel_fixed_0.5.parquet"
PORTFOLIO_CACHE = DATA / "portfolio/panel_fixed_0.5"
CACHE = Path("data/prism_slide")
OUT = Path("reports/prism/slide-penalty")

CANDIDATES = {
    "today": {"Liquidity": 30, "Volatility": 50, "Drawdown": 10, "Tail risk": 10},
    "a": {"Liquidity": 30, "Volatility": 40, "Drawdown": 10, "Tail risk": 10, TD: 10},
    "b": {"Liquidity": 30, "Volatility": 30, "Drawdown": 10, "Tail risk": 10, TD: 20},
    "c": {"Liquidity": 30, "Volatility": 35, "Drawdown": 25, "Tail risk": 10},
}

# Slide check
SLIDE_DAYS = 100
TOP = 30
SLIDE_DROP = -0.20
SLIDE_LOOKBACK = 90
WATCH = ["xyo", "sleepless-ai"]


@contextlib.contextmanager
def trend_damage_part():
    """grade() reads PART_NAMES; add Trend damage to it for this block only, then restore."""
    PART_NAMES.append(TD)
    try:
        assert grade_mod.PART_NAMES is PART_NAMES
        yield
    finally:
        PART_NAMES.remove(TD)


def drawdown_90() -> pd.DataFrame:
    """slug, date, drawdown_90 from prism.features.price_parts, cached under data/prism_slide/."""
    path = CACHE / "drawdown_90.parquet"
    if path.exists():
        return pd.read_parquet(path)
    CACHE.mkdir(parents=True, exist_ok=True)
    dd = price_parts(load_ohlcv(DATA / "prism"))[["slug", "date", "drawdown_90"]]
    dd.to_parquet(path)
    return dd


def add_trend_damage(panel: pd.DataFrame, dd: pd.DataFrame) -> pd.DataFrame:
    """The panel plus a Trend damage rank column (see the module docstring)."""
    dd = dd.sort_values(["slug", "date"]).reset_index(drop=True)
    roll = dd.set_index("date").groupby("slug", sort=False)["drawdown_90"]
    for win, rows in TD_WINDOWS.items():
        dd[f"td_{win}"] = roll.rolling(win, min_periods=rows).mean().to_numpy()
    df = panel.merge(dd[["slug", "date", "td_30D", "td_180D"]], on=["slug", "date"], how="left")
    rankable = ~(df["excluded"].astype(bool) | df["too_thin"].astype(bool) | df["too_new"].astype(bool))
    rk = {w: day_pct(df[f"td_{w}"].where(rankable), df["date"]) for w in TD_WINDOWS}
    df[TD] = blend(rk["30D"], rk["180D"], LONG_SHARE)
    return df.drop(columns=["td_30D", "td_180D"])


def graded(panel: pd.DataFrame, weights: dict) -> pd.DataFrame:
    """portfolio.data.daily_grades with these weights: graded rows, slug, date, grade."""
    g = grade(panel, weights)
    return g.loc[g["status"] == "graded", ["slug", "date", "grade"]].reset_index(drop=True)


def m2(name: str, weights: dict) -> M2Fixed:
    m = M2Fixed({p: float(weights.get(p, 0)) for p in PART_NAMES})
    m.name = name
    return m


# ---- bar 1 ----

def bar1(panel: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    methods = [M0Baseline()] + [m2(k, w) for k, w in CANDIDATES.items()]
    t = time.time()
    res = walk_forward(panel, methods, years=range(2018, 2027))
    return res, {"bar1_walk_forward_s": round(time.time() - t, 1)}


# ---- bar 2 ----

def prices() -> pd.DataFrame:
    """run2-fixed-rules prices: the cached close table, close <= 0 removed, clean_prices applied."""
    close = pd.read_parquet(PORTFOLIO_CACHE / "close.parquet")
    close, _ = clean_prices(close.where(close > 0))
    return close


def bar2(grades: dict, close: pd.DataFrame) -> tuple[dict, dict, dict]:
    """The three bar tests per candidate. B3 and the 200 C2 runs read only which coins are graded,
    which does not depend on the weights (R22), so they are simulated once and shared."""
    times = {}
    keys = {k: set(zip(g["slug"], g["date"])) for k, g in grades.items()}
    base = keys["today"]
    assert all(v == base for v in keys.values()), "graded set differs between candidates"
    days = s.rebalance_days(START, close.index[-1])
    g0 = grades["today"]
    mcap = pd.read_parquet(PORTFOLIO_CACHE / "mcap.parquet")
    t = time.time()
    shared = {"B3": s.b3(days, g0, mcap), **{c2_name(i): s.c2(days, g0, i) for i in C2_SEEDS}}
    shared_res = run_all(shared, close, COST)
    times["bar2_shared_B3_C2_s"] = round(time.time() - t, 1)
    c2_names = [c2_name(i) for i in C2_SEEDS]
    bars, tables = {}, {}
    for k, g in grades.items():
        t = time.time()
        own = run_all({"P1": s.p1(days, g), "C1": s.c1(days, g)}, close, COST)
        yt = year_table({**shared_res, **own})
        bars[k], tables[k] = bar(yt, c2_names), yt
        times[f"bar2_{k}_s"] = round(time.time() - t, 1)
    return bars, tables, times


# ---- bar 3 ----

def ret_90(close: pd.DataFrame) -> pd.DataFrame:
    """Long frame slug, date, ret_90 = close_t / close_{t-90 days} - 1 (gaps of up to 7 days carried)."""
    c = close.ffill(limit=7)
    r = (c / c.shift(SLIDE_LOOKBACK) - 1).stack().rename("ret_90").reset_index()
    r.columns = ["date", "slug", "ret_90"]
    return r


def bar3(grades: dict, r90: pd.DataFrame) -> dict:
    out = {}
    for k, g in grades.items():
        last = g["date"].max()
        win = g[g["date"] > last - pd.Timedelta(days=SLIDE_DAYS)].copy()
        win = win.sort_values(["date", "grade", "slug"], ascending=[True, False, True])
        win["rank"] = win.groupby("date").cumcount() + 1
        win = win.merge(r90, on=["slug", "date"], how="left")
        top = win[win["rank"] <= TOP]
        slide = top[top["ret_90"] <= SLIDE_DROP]
        n_days = top["date"].nunique()
        last_top = top[top["date"] == last]
        out[k] = {
            "first_day": str(win["date"].min().date()), "last_day": str(last.date()), "n_days": int(n_days),
            "mean_daily_top30_in_slide": float(slide.groupby("date").size().reindex(top["date"].unique(), fill_value=0).mean()),
            "distinct_coins_top30_in_slide": int(slide["slug"].nunique()),
            "last_day_top30_in_slide": int((last_top["ret_90"] <= SLIDE_DROP).sum()),
            "last_day_top30_in_slide_slugs": sorted(last_top.loc[last_top["ret_90"] <= SLIDE_DROP, "slug"]),
            "watch": {},
        }
        for sl in WATCH:
            w = win[win["slug"] == sl]
            lr = w[w["date"] == last]
            out[k]["watch"][sl] = {
                "last_day_rank": int(lr["rank"].iloc[0]) if len(lr) else None,
                "last_day_grade": float(lr["grade"].iloc[0]) if len(lr) else None,
                "last_day_ret_90": float(lr["ret_90"].iloc[0]) if len(lr) else None,
                "days_in_top30": int((w["rank"] <= TOP).sum()),
                "best_rank": int(w["rank"].min()) if len(w) else None,
            }
        out[k]["last_day_n_graded"] = int((g["date"] == last).sum())
    return out


def main():
    t0 = time.time()
    runtimes = {}
    OUT.mkdir(parents=True, exist_ok=True)

    t = time.time()
    dd = drawdown_90()
    runtimes["drawdown_90_s"] = round(time.time() - t, 1)
    t = time.time()
    panel = add_trend_damage(pd.read_parquet(PANEL), dd)
    runtimes["panel_and_trend_damage_s"] = round(time.time() - t, 1)

    with trend_damage_part():
        t = time.time()
        grades = {k: graded(panel, w) for k, w in CANDIDATES.items()}
        runtimes["grades_s"] = round(time.time() - t, 1)
        # today's weights through this path equal the production function exactly
        prod = daily_grades(panel.drop(columns=[TD]))
        assert prod.equals(grades["today"]), "today's grades differ from portfolio.data.daily_grades"

        res1, t1 = bar1(panel)
        runtimes.update(t1)
    res1.to_csv(OUT / "bar1_walkforward.csv", index=False)
    b1 = {k: {**wins(res1, k, "M0"), **res1[res1["method"] == k][["auc_crash", "auc_death", "median_daily_rank_change"]]
                .agg({"auc_crash": "mean", "auc_death": "mean", "median_daily_rank_change": "median"}).to_dict()}
          for k in CANDIDATES}
    b1["M0"] = res1[res1["method"] == "M0"][["auc_crash", "auc_death", "median_daily_rank_change"]].agg(
        {"auc_crash": "mean", "auc_death": "mean", "median_daily_rank_change": "median"}).to_dict()
    # per year vs today's weights
    piv = res1.pivot(index="year", columns="method", values=["auc_crash", "auc_death"])
    for k in ("a", "b", "c"):
        b1[k]["years_ge_today_crash"] = int((piv["auc_crash"][k] >= piv["auc_crash"]["today"]).sum())
        b1[k]["years_ge_today_death"] = int((piv["auc_death"][k] >= piv["auc_death"]["today"]).sum())

    t = time.time()
    close = prices()
    runtimes["prices_s"] = round(time.time() - t, 1)
    b2, tables, t2 = bar2(grades, close)
    runtimes.update(t2)
    pd.concat([tb.assign(candidate=k) for k, tb in tables.items()]).to_csv(OUT / "bar2_year_table.csv", index=False)

    t = time.time()
    raw_close = pd.read_parquet(PORTFOLIO_CACHE / "close.parquet")
    b3 = bar3(grades, ret_90(raw_close.where(raw_close > 0)))
    runtimes["bar3_s"] = round(time.time() - t, 1)

    runtimes["total_s"] = round(time.time() - t0, 1)
    result = {"candidates": CANDIDATES, "panel": str(PANEL), "bar1": b1, "bar2": b2, "bar3": b3,
              "runtimes": runtimes}
    (OUT / "results.json").write_text(json.dumps(result, indent=1, default=str) + "\n")
    print(json.dumps({"bar1": b1, "bar2": {k: {t_: v[t_]["pass"] for t_ in ("test1", "test2", "test3")}
                                           for k, v in b2.items()}, "bar3": b3, "runtimes": runtimes},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
