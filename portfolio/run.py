"""Runner: every portfolio with and without cost, the bar, C2 rank, GA gap, leaks and a plain verdict.

python -m portfolio.run --panel data/prism/panel_0.5.parquet --name run1-today-rules
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio import strategies as s
from portfolio.data import clean_prices, load_inputs
from portfolio.engine import simulate
from portfolio.ga import p3
from portfolio.metrics import bar, c2_rank, year_table

START = pd.Timestamp("2018-01-01")
COST = 0.002
C2_SEEDS = range(200)
OUT_ROOT = Path("reports/prism/portfolio-sim")
KNOWN_LEAKS = ["comtech-gold", "openai-pre-ipo-stock-republic", "vnx-gold", "gold-kau", "goldgr"]
SUSPECT_CALM = ["kiichain", "adi-token", "coindepo", "wfi"]
JUMP = 9.0  # a one-day gain above +900%
ORDER = ["B1", "B2", "B3", "B4", "P1", "P2", "P3", "P4", "C1", "C2 median"]
BAR_TEXT = """1. P1 has a smaller max drawdown AND lower volatility than both B3 and C2's median in ≥ 6 of 9 test years;
2. P1's whole-period Sharpe ≥ B3's;
3. C1's max drawdown is worse than P1's in ≥ 6 of 9 years AND over the whole period.

3 passes = yes, 1–2 = partly, 0 = no. Bar tests use the with-cost results."""


def c2_name(seed: int) -> str:
    return f"C2_{seed:03d}"


def is_leak(slug: str) -> bool:
    return slug in KNOWN_LEAKS or "stock" in slug or "pre-ipo" in slug


def weight_days(schedule: dict, last: pd.Timestamp) -> pd.Series:
    """Schedule weight x days held (t+1 .. next rebalance), summed per coin."""
    days = sorted(schedule)
    ends = days[1:] + [pd.Timestamp(last)]
    total = pd.Series(dtype=float)
    for t, end in zip(days, ends):
        n = (end - t).days
        if n > 0:
            total = total.add(schedule[t] * n, fill_value=0.0)
    return total


def leak_shares(schedule: dict, last: pd.Timestamp) -> dict:
    wd = weight_days(schedule, last)
    share = wd / wd.sum()
    leaks = sorted(c for c in share.index if is_leak(c))
    calm = [c for c in SUSPECT_CALM if c in share.index]
    return {
        "known_leaks_share": float(share.reindex(leaks).sum()),
        "suspect_calm_share": float(share.reindex(calm).sum()),
        "known_leaks_per_coin": {c: float(share[c]) for c in leaks},
        "suspect_calm_per_coin": {c: float(share.get(c, 0.0)) for c in SUSPECT_CALM},
        "top20_coins": {c: float(v) for c, v in share.sort_values(ascending=False).head(20).items()},
    }


def price_jumps(schedule: dict, rets: pd.DataFrame, last: pd.Timestamp, jump: float = JUMP) -> dict:
    """Held coin-days with a one-day return above `jump`: likely bad prices, not real gains."""
    days = sorted(schedule)
    ends = days[1:] + [pd.Timestamp(last)]
    hits = []
    for t, end in zip(days, ends):
        win = rets[(rets.index > t) & (rets.index <= end)].reindex(columns=schedule[t].index)
        st = win.stack()
        hits += [(d, c, float(v)) for (d, c), v in st[st > jump].items()]
    hits.sort(key=lambda h: -h[2])
    return {"n": len(hits), "coins": sorted({c for _, c, _ in hits}),
            "largest": [{"date": d.date().isoformat(), "slug": c, "ret": v} for d, c, v in hits[:5]]}


def no_grade_weeks(scheds: dict, grades: pd.DataFrame, days, names, last) -> list[dict]:
    """Rebalance days with no grades: each portfolio skips the rebalance and keeps what it held."""
    graded = set(pd.to_datetime(grades["date"].unique()))
    out = []
    for t in (d for d in days if d not in graded):
        held = {}
        for k in names:
            prior = [d for d in scheds[k] if d <= t]
            if prior:
                start = max(prior)
                end = min([d for d in scheds[k] if d > t], default=pd.Timestamp(last))
                held[k] = {"rebalanced": t in scheds[k], "weights_from": start.date().isoformat(),
                           "held_days": int((end - start).days), "n_coins": int(len(scheds[k][start]))}
        out.append({"date": t.date().isoformat(), "held": held})
    return out


def schedules(grades, close, mcap, days):
    out = {
        "B1": s.b1(days), "B2": s.b2(days),
        "B3": s.b3(days, grades, mcap), "B4": s.b4(days, grades, mcap),
        "P1": s.p1(days, grades), "P2": s.p2(days, grades),
        "P4": s.p4(days, grades), "C1": s.c1(days, grades),
    }
    out["P3"], fit_log = p3(days, grades, close)
    for seed in C2_SEEDS:
        out[c2_name(seed)] = s.c2(days, grades, seed)
    return out, fit_log


def run_all(scheds: dict, close: pd.DataFrame, cost: float) -> dict:
    res = {}
    for name, sch in scheds.items():
        cols = sorted(set().union(*(w.index for w in sch.values())) & set(close.columns))
        res[name] = simulate(sch, close[cols], cost)
    return res


def _jsonable(x):
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, (np.floating, float)):
        return None if np.isnan(x) else float(x)
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def _dump(obj, path: Path):
    path.write_text(json.dumps(_jsonable(obj), indent=2) + "\n")


def equity_frame(res: dict, c2_names: list[str], suffix: str) -> pd.DataFrame:
    named = {k: v["equity"] for k, v in res.items() if k not in c2_names}
    c2 = pd.DataFrame({k: res[k]["equity"] for k in c2_names})
    named["C2 median"] = c2.median(axis=1)
    named["C2 p10"] = c2.quantile(0.10, axis=1)
    named["C2 p90"] = c2.quantile(0.90, axis=1)
    return pd.DataFrame(named).add_suffix(suffix)


def summary_rows(table: pd.DataFrame, c2_names: list[str]) -> pd.DataFrame:
    t = table[table["year"].astype(str) == "all"].set_index("portfolio")
    cols = ["cagr", "vol", "sharpe", "max_dd", "worst_week", "turnover"]
    out = t.loc[[n for n in ORDER if n in t.index], cols]
    out.loc["C2 median"] = t.loc[c2_names, cols].median()
    return out


def pct(x) -> str:
    return "n/a" if x is None or np.isnan(x) else f"{x * 100:.1f}%"


def num(x, d=2) -> str:
    return "n/a" if x is None or np.isnan(x) else f"{x:.{d}f}"


def verdict_md(name, b, summ, summ0, rank, fit_log, p3_sharpe, p3_sharpe0, leaks,
               counts, last, years_tested, jumps, rules="today's rules", no_grade=None, bad=None) -> str:
    v = b["verdict"]
    passed = [k for k in ("test1", "test2", "test3") if b[k]["pass"]]
    n_years = len(years_tested)
    failed1 = [y for y in years_tested if y not in b["test1"]["years_passed"]]
    failed3 = [y for y in years_tested if y not in b["test3"]["years_passed"]]
    p1, b3 = summ.loc["P1"], summ.loc["B3"]
    ins = fit_log["in_sample_sharpe"].dropna()
    rk = rank.get("all", {})
    short = counts[counts < 25]

    L = [f"# Prism Score portfolio backtest: {name}", ""]
    L += [f"**Does the Prism Score make sense on {rules}: {v}.** "
          f"It passes {b['passes']} of 3 tests ({', '.join(passed) or 'none'}).", ""]
    L += [f"Test period: 1 Jan 2018 to {last:%-d %b %Y}, rebalanced every 7 days. "
          f"Costs 0.2% of turnover (0.1% fee + 0.1% slippage). "
          f"2026 is partial (to {last:%-d %b}).", ""]
    L += ["## The bar (fixed before any result)", "", BAR_TEXT, ""]

    L += ["## Test 1: P1 safer than B3 and the C2 median, year by year", ""]
    L += [f"Result: **{'pass' if b['test1']['pass'] else 'fail'}**. "
          f"P1 passed {b['test1']['n_years']} of {n_years} years "
          f"({', '.join(map(str, b['test1']['years_passed'])) or 'none'}). "
          f"Failed: {', '.join(map(str, failed1)) or 'none'}. It needs 6. "
          "2026 is partial but counts as a test year.", ""]
    L += ["| Year | P1 max DD | B3 max DD | C2 med max DD | P1 vol | B3 vol | C2 med vol | Pass |",
          "|---|---|---|---|---|---|---|---|"]
    for y in years_tested:
        d = b["test1"]["detail"][y]
        tag = f"{y} (partial)" if y == 2026 else str(y)
        L.append(f"| {tag} | {pct(d['P1_max_dd'])} | {pct(d['B3_max_dd'])} | {pct(d['C2_median_max_dd'])} "
                 f"| {pct(d['P1_vol'])} | {pct(d['B3_vol'])} | {pct(d['C2_median_vol'])} "
                 f"| {'yes' if d['pass'] else 'no'} |")
    L += [""]

    t2 = b["test2"]
    L += ["## Test 2: P1's whole-period Sharpe at least B3's", ""]
    L += [f"Result: **{'pass' if t2['pass'] else 'fail'}**. "
          f"P1 Sharpe {num(t2['P1_sharpe'])}, B3 Sharpe {num(t2['B3_sharpe'])} "
          f"(daily returns, n = {(last - pd.Timestamp('2018-01-01')).days + 1} days).", ""]

    t3 = b["test3"]
    L += ["## Test 3: C1 (bottom 25) has worse drawdowns than P1", ""]
    L += [f"Result: **{'pass' if t3['pass'] else 'fail'}**. "
          f"C1 was worse in {t3['n_years']} of {n_years} years "
          f"({', '.join(map(str, t3['years_passed'])) or 'none'}). "
          f"Not worse: {', '.join(map(str, failed3)) or 'none'}. "
          f"Whole period: C1 max drawdown {pct(t3['C1_max_dd'])}, P1 {pct(t3['P1_max_dd'])} "
          f"({'worse' if t3['whole_period_pass'] else 'not worse'}).", ""]

    L += ["## Whole period, with cost (2018 to 2026)", ""]
    L += ["| Portfolio | CAGR | Vol | Sharpe | Max DD | Worst week | Turnover / yr |",
          "|---|---|---|---|---|---|---|"]
    yrs = (last - pd.Timestamp("2018-01-01")).days / 365
    for n, r in summ.iterrows():
        L.append(f"| {n} | {pct(r['cagr'])} | {pct(r['vol'])} | {num(r['sharpe'])} | {pct(r['max_dd'])} "
                 f"| {pct(r['worst_week'])} | {num(r['turnover'] / yrs, 1)} |")
    L += ["", "C2 median is the median of 200 random-25 runs, metric by metric. "
          "Turnover / yr is the summed weekly turnover divided by the years tested.", ""]
    L += [f"P1 vs B3: CAGR {pct(p1['cagr'])} vs {pct(b3['cagr'])}, vol {pct(p1['vol'])} vs {pct(b3['vol'])}, "
          f"Sharpe {num(p1['sharpe'])} vs {num(b3['sharpe'])}, max drawdown {pct(p1['max_dd'])} vs {pct(b3['max_dd'])}.", ""]

    L += ["## P1 among the 200 random portfolios (C2)", ""]
    L += [f"Whole period, with cost. Share of the 200 C2 runs that P1 beats (n = 200):",
          f"- Sharpe: P1 beats {pct(rk.get('sharpe'))}.",
          f"- Max drawdown (smaller loss): P1 beats {pct(rk.get('max_dd'))}.",
          f"- Volatility (lower): P1 beats {pct(rk.get('vol'))}.",
          f"- CAGR: P1 beats {pct(rk.get('cagr'))}.", ""]

    gap = ins.mean() - p3_sharpe if len(ins) else float("nan")
    L += ["## GA (P3): in-sample vs out-of-sample", ""]
    L += [f"- In-sample Sharpe, mean over {len(ins)} weekly fits: {num(ins.mean())} "
          f"(fallbacks to equal weight: {int(fit_log['fallback'].sum())} of {len(fit_log)}).",
          f"- Out-of-sample Sharpe, whole period: {num(p3_sharpe)} with cost, {num(p3_sharpe0)} without.",
          f"- Gap: {num(gap)}. P1 (equal weight) Sharpe is {num(p1['sharpe'])}.",
          ("- P3 wins only in-sample: out of sample it does not beat P1."
           if p3_sharpe < p1["sharpe"] else "- P3 also beats P1 out of sample."), ""]

    L += ["## Leaks (share of weight-days)", ""]
    L += ["Weight-days = the schedule weight times the days it was held, over all weeks.", ""]
    for k in ("P1", "P3"):
        lk = leaks[k]
        per = ", ".join(f"{c} {pct(x)}" for c, x in lk["known_leaks_per_coin"].items()) or "none held"
        calm = ", ".join(f"{c} {pct(x)}" for c, x in lk["suspect_calm_per_coin"].items())
        L += [f"- {k}: known leaks (stock / pre-IPO tokens, Comtech Gold) {pct(lk['known_leaks_share'])} ({per}).",
              f"- {k}: suspect calm coins {pct(lk['suspect_calm_share'])} ({calm})."]
    L += [""]

    L += ["## Cost: with vs without", ""]
    L += ["| Portfolio | CAGR with cost | CAGR no cost | Sharpe with | Sharpe without |", "|---|---|---|---|---|"]
    for n in summ.index:
        L.append(f"| {n} | {pct(summ.loc[n, 'cagr'])} | {pct(summ0.loc[n, 'cagr'])} "
                 f"| {num(summ.loc[n, 'sharpe'])} | {num(summ0.loc[n, 'sharpe'])} |")
    L += [""]

    L += ["## Price data warning", "",
          "Some held coins jump more than +900% in one day. Most look like bad prices, "
          "then fall back. Each jump is a fake gain and, when it reverses, a fake drawdown.", ""]
    for k, j in jumps.items():
        big = ", ".join(f"{h['slug']} {h['ret'] * 100:,.0f}% on {h['date']}" for h in j["largest"][:3])
        L.append(f"- {k}: {j['n']} held coin-days, {len(j['coins'])} coins" + (f". Largest: {big}." if big else "."))
    if bad is None:
        L += ["", "C1's CAGR and volatility above come from these jumps and mean nothing. "
              "Its drawdowns in years with a jump are suspect too, so test 3 is the weakest of the three.", ""]
    else:
        L += ["", f"This run uses clean prices: {bad['n_spikes']} one-day spikes (> 10x, back below 2x within "
              f"7 days) and {bad['n_dips']} one-day dips (< 1/10, back above half within 7 days) on "
              f"{bad['n_coins']} coins were replaced with the last good close before simulating "
              "(a 0% day; the coin stays buyable, so the 7-day look ahead changes no pick or weight). "
              "Jumps left above are moves that held for more than 7 days. The filter applies to the simulation only; "
              "the Prism grades are unchanged. Per-coin counts are in bad_prices.json.", ""]

    L += ["## Notes", "",
          f"- 2026 is partial: it runs to {last:%-d %b %Y}.",
          f"- Weeks where the graded set had fewer than 25 coins: {len(short)}"
          + (f" (smallest {int(short.min())}, last on {short.index.max():%-d %b %Y})." if len(short) else "."),
          "- Return alone never decides the verdict.", ""]
    if no_grade is not None:
        weeks = no_grade["weeks"]
        L += [f"- Rebalance days with no grades at all: {len(weeks)} of {no_grade['n_days']}"
              + (" (" + ", ".join(w["date"] for w in weeks) + ")." if weeks else ".")
              + " The count of weeks under 25 coins above covers graded weeks only."]
        for w in weeks:
            kept = {k: h for k, h in w["held"].items() if not h["rebalanced"]}
            spans = sorted({(h["weights_from"], h["held_days"]) for h in kept.values()})
            span = "; ".join(f"set on {f} for {n} days" for f, n in spans)
            L.append(f"  - {w['date']}: {', '.join(sorted(kept))} skipped the rebalance and kept the weights "
                     f"{span}. Not checked: {', '.join(no_grade['not_checked'])} (no weekly grade rebalance). "
                     "Details in run_info.json.")
        L += [""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--clean-prices", action="store_true", help="replace reverting one-day spikes and dips with the last good close")
    ap.add_argument("--rules", default="today's rules", help="wording for the verdict line")
    args = ap.parse_args(argv)
    t0 = time.time()

    grades, close, mcap = load_inputs(Path(args.panel))
    close = close.where(close > 0)  # Ruling T2a: a close <= 0 breaks equity
    bad = None
    if args.clean_prices:
        close, bad_counts = clean_prices(close)
        bad = {"n_coins": len(bad_counts), "n_spikes": int(bad_counts["spikes"].sum()),
               "n_dips": int(bad_counts["dips"].sum()),
               "per_coin": {c: {"spikes": int(r.spikes), "dips": int(r.dips)} for c, r in bad_counts.iterrows()}}
    last = close.index[-1]
    days = s.rebalance_days(START, last)
    scheds, fit_log = schedules(grades, close, mcap, days)
    c2_names = [c2_name(i) for i in C2_SEEDS]

    res = run_all(scheds, close, COST)
    res0 = run_all(scheds, close, 0.0)
    yt, yt0 = year_table(res), year_table(res0)
    b = bar(yt, c2_names)
    rank = c2_rank(yt, c2_names, "P1")
    leaks = {k: leak_shares(scheds[k], last) for k in ("P1", "P3")}
    summ, summ0 = summary_rows(yt, c2_names), summary_rows(yt0, c2_names)
    years_tested = sorted(b["test1"]["detail"])
    not_weekly = ["B1", "B2", "P4"]
    no_grade = no_grade_weeks(scheds, grades, days, [k for k in ORDER if k in scheds and k not in not_weekly], last)

    out = OUT_ROOT / args.name
    out.mkdir(parents=True, exist_ok=True)
    pd.concat([yt.assign(cost=COST), yt0.assign(cost=0.0)]).to_csv(out / "year_table.csv", index=False)
    eq = pd.concat([equity_frame(res, c2_names, ""), equity_frame(res0, c2_names, " no cost")], axis=1)
    eq.index.name = "date"
    eq.to_csv(out / "equity_curves.csv")
    fit_log.to_csv(out / "ga_fit_log.csv", index=False)
    _dump({"cost": COST, "rank": rank}, out / "c2_rank.json")
    _dump(b, out / "bar.json")
    _dump(leaks, out / "leaks.json")
    counts = s.pick_counts(scheds["P1"])
    rets = close.pct_change(fill_method=None)
    jumps = {k: price_jumps(scheds[k], rets, last) for k in ("P1", "P3", "C1", "B3")}
    _dump(jumps, out / "price_jumps.json")
    if bad is not None:
        _dump(bad, out / "bad_prices.json")
    (out / "verdict.md").write_text(verdict_md(
        args.name, b, summ, summ0, rank, fit_log,
        float(summ.loc["P3", "sharpe"]), float(summ0.loc["P3", "sharpe"]),
        leaks, counts, last, years_tested, jumps, args.rules,
        {"weeks": no_grade, "n_days": len(days), "not_checked": not_weekly}, bad))
    runtime = time.time() - t0
    _dump({"panel": args.panel, "first_day": START.date().isoformat(), "last_day": last.date().isoformat(),
           "rebalance_days": len(days), "c2_runs": len(c2_names), "cost": COST,
           "rebalance_days_with_grades": len(days) - len(no_grade), "no_grade_weeks": no_grade,
           "clean_prices": bool(args.clean_prices),
           "p1_weeks_under_25": int((counts < 25).sum()), "runtime_seconds": round(runtime, 1)},
          out / "run_info.json")
    print(f"{args.name}: verdict {b['verdict']} ({b['passes']}/3), {runtime:.1f} s -> {out}")


if __name__ == "__main__":
    main()
