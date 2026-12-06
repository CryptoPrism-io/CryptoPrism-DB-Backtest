"""Signals v2: which way of choosing among the breakout coins beats random choice steadily?

`python -m signals.v2` runs every candidate ranking on the frozen rules A-B-k3-f50-L (timing, exits,
regime A, k = 3, grade floor, sizing and slots unchanged), puts each through the v1 bar with the v1
machinery (signals.research), runs the v1 robustness checks (signals.checks) on the best one, and
writes reports/signals/v2/. Sealed: only load() is called, never load(unseal=True).
"""
import argparse
import json
import os
import pickle
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.metrics import metrics
from signals import checks, research
from signals.data import SEAL_DATE, assert_sealed, load
from signals.features import features
from signals.ranks import LABELS, RANKS, SHUFFLE
from signals.research import (BAR_TEXT, END, START, TEST_YEARS, _jsonable, _num, _pct, _table, bar, btc_equity,
                              chain, controls, run_grid, walk_forward)
from signals.rules import regime
from signals.sim import Config, _long_strength

LIVE = Config("A", "B", 3.0, 50.0, "long")
OUT_DIR = Path("reports/signals/v2")
CACHE = Path("data/signals_v2/results.pkl")
SEEDS = range(200)
SHUFFLE_SEEDS = range(50)
ROBUST_KEYS = ("base", "k2", "k4", "cost2", "slots5", "slots15", "leave_out", "top50", "top150")
WF_LABEL = "walk-forward choice among (1)-(5)"


def candidates() -> list[Config]:
    return [replace(LIVE, rank=r) for r in RANKS]


def short(cfg: Config) -> str:
    return "live rule" if cfg.rank is None else LABELS[cfg.rank].split(":")[0]


def label(cfg: Config) -> str:
    return "live rule (v1 ranking: 5d/50d mean of close × volume)" if cfg.rank is None else LABELS[cfg.rank]


def crowding(inp, feat, cfg: Config, trades: pd.DataFrame) -> dict:
    """How often the ranking can matter: entry days on which more coins fired (bull day, not already
    held) than the book opened. On every other day each ranking buys the same coins."""
    s = _long_strength(inp, feat, cfg).loc[f"{TEST_YEARS[0]}-01-01":END]
    held = pd.DataFrame(False, index=s.index, columns=s.columns)
    for t in trades.itertuples():
        held.loc[t.entry_date:(END if pd.isna(t.exit_date) else t.exit_date - pd.Timedelta(days=1)), t.slug] = True
    bull = regime(feat, cfg.regime)["bull"].reindex(s.index).fillna(False)
    cand = (s.notna() & ~held).sum(axis=1).where(bull, 0)
    opened = trades.groupby(trades["entry_date"] - pd.Timedelta(days=1)).size().reindex(s.index, fill_value=0)
    entry = opened > 0
    return {"entry_days": int(entry.sum()), "choice_days": int((entry & (cand > opened)).sum()),
            "full_days_with_candidates": int(((opened == 0) & (cand > 0)).sum()),
            "candidates_on_entry_days": int(cand[entry].sum()), "opened": int(opened.sum())}


def per_year(eq: pd.DataFrame) -> dict[int, float]:
    return research.yearly_sharpe(eq)


def run(workers: int, seeds=SEEDS, shuffle_seeds=SHUFFLE_SEEDS) -> dict:
    t0 = time.time()
    inp = load()
    for name in ("open_c", "high_c", "low_c", "close_c", "universe", "shortable"):
        assert_sealed(getattr(inp, name))
    feat = features(inp)
    btc = btc_equity(inp)
    cands = candidates()
    shuffles = [replace(LIVE, rank=f"{SHUFFLE}{s}") for s in shuffle_seeds]
    grid, runs = run_grid(inp, feat, [LIVE, *cands, *shuffles], workers=1)
    grid = grid[np.isclose(grid["funding"], research.RANK_FUNDING)]

    books, picks = {}, {}
    for c in [LIVE, *cands]:
        p, b = walk_forward(grid[grid["config"] == c.name], runs, long_only=True)
        picks[c.name], books[c.name] = p, b
    names = {c.name for c in cands}
    wf_picks, wf_book = walk_forward(grid[grid["config"].isin(names)], runs, long_only=True)

    rand = {c.name: controls(inp, feat, picks[c.name], runs, seeds, workers) for c in [LIVE, *cands]}
    wf_rand = [chain(wf_picks, {n: rand[n][i].equity for n in {c.name for c in wf_picks.values()}})
               for i in range(len(list(seeds)))]

    shuffle_years = [per_year(chain({y: s for y in TEST_YEARS}, {s.name: runs[(s.name, research.RANK_FUNDING)].equity}))
                     for s in shuffles]
    shuffle_med = {y: float(np.median(v)) if (v := [d[y] for d in shuffle_years if not np.isnan(d[y])]) else np.nan
                   for y in TEST_YEARS}
    shuffle_whole = float(np.median([metrics(chain({y: s for y in TEST_YEARS},
                                                   {s.name: runs[(s.name, research.RANK_FUNDING)].equity}))["sharpe"]
                                     for s in shuffles]))

    rows = {}
    for key, book, rnd, pk in [*[(c.name, books[c.name].equity, [r.equity for r in rand[c.name]], picks[c.name])
                                 for c in [LIVE, *cands]], (WF_LABEL, wf_book.equity, wf_rand, wf_picks)]:
        b = bar(book, rnd, btc)
        yrs = per_year(book)
        rows[key] = {"bar": b, "years_vs_shuffle": sum(bool(yrs[y] > shuffle_med[y]) for y in TEST_YEARS),
                     "picks": {y: c.name for y, c in pk.items()}, "metrics": metrics(book),
                     "random_whole": [metrics(r)["sharpe"] for r in rnd]}
    crowd = {c.name: crowding(inp, feat, c, runs[(c.name, research.RANK_FUNDING)].trades) for c in [LIVE, *cands]}
    return {"rows": rows, "shuffle_median": shuffle_med, "shuffle_whole": shuffle_whole, "crowding": crowd,
            "btc": metrics(btc), "seeds": len(list(seeds)), "shuffle_seeds": len(list(shuffle_seeds)),
            "runtime_main": time.time() - t0}


def best_candidate(rows: dict) -> Config:
    key = max((c for c in candidates()), key=lambda c: (rows[c.name]["bar"]["test1"]["n_years"],
                                                        rows[c.name]["bar"]["test2"]["book_sharpe"]))
    return key


def robustness(best: Config, workers: int, seeds=SEEDS) -> list[dict]:
    """The v1 checks that apply, on the best candidate as a fixed rule (no grid re-pick)."""
    settings = [s for s in checks.SETTINGS if s.key in ROBUST_KEYS]
    seeds = list(seeds)
    btc = btc_equity(load())
    out = []
    for top_n in sorted({s.top_n for s in settings}):
        group = [s for s in settings if s.top_n == top_n]
        ex = ProcessPoolExecutor(workers, initializer=checks._init, initargs=(top_n,)) if workers > 1 else None
        try:
            if ex is None:
                checks._init(top_n)
            cfgs = {s.key: checks.frozen_for(s, best) for s in group}
            real = checks._map(ex, checks._real_task, [([cfgs[s.key]], s.cost, s.slots) for s in group])
            real = {s.key: r[0][1] for s, r in zip(group, real)}
            tasks = [(cfgs[s.key], real[s.key].open_counts, seeds[i:i + 25], s.cost, s.slots)
                     for s in group for i in range(0, len(seeds), 25)]
            res = checks._map(ex, checks._random_task, tasks)
        finally:
            if ex is not None:
                ex.shutdown()
        rnd = {}
        for (c, _, _, cost, slots), chunk in zip(tasks, res):
            rnd.setdefault((c.name, cost, slots), []).extend(eq for _, eq in chunk)
        for s in group:
            c = cfgs[s.key]
            j = checks.judge(real[s.key].equity, rnd[(c.name, s.cost, s.slots)], btc, s.leave_out)
            out.append({"key": s.key, "label": s.label, "config": c.name, **j})
    order = {k: i for i, k in enumerate(ROBUST_KEYS)}
    return sorted(out, key=lambda r: order[r["key"]])


# report --------------------------------------------------------------------------------------

def _yn(x: bool) -> str:
    return "pass" if x else "FAIL"


def write_verdict(path: Path, r: dict, best: Config, rob: list[dict], v1_checks: dict | None) -> None:
    rows, btc = r["rows"], r["btc"]
    order = [LIVE, *candidates()]
    bk = rows[best.name]["bar"]
    passes = bk["verdict"] == "yes"
    rob_t1 = sum(x["test1"] for x in rob)
    rob_all = sum(x["all_pass"] for x in rob)
    L = ["# Signals v2: coin choice on breakout days", "",
         f"**Does any candidate pass the bar: {'yes' if passes else 'no'}.**", "",
         f"Data sealed at {SEAL_DATE.date()}. Nothing after that date was read; the forward sample stays sealed.", "",
         "## What was tested", "",
         "The live rules A-B-k3-f50-L stay as they are: BTC above its 200-day average (regime A), the breakout entry "
         "(a close above the 55-day high on 1.5x volume while the coin is calm), the 3-ATR trail, grade floor 50, "
         "long only, 1% risk per trade, 10 slots. The same coins fire on the same days. Only the order in which "
         "the fired coins fill the free slots changes. The candidates, all of them, fixed before any result:", "",
         *[f"- {LABELS[k]}" for k in RANKS], "",
         "The live rule ranks by its own breakout volume ratio (5-day vs 50-day mean of close × volume). It is the "
         "reference row.", "",
         "## The bar (verbatim, from v1)", "", BAR_TEXT, "",
         "Each candidate is a fixed rule, so its walk-forward book uses the same rule every year. The last row is "
         "the honest walk-forward version: each year it takes the candidate with the best Sharpe over 2014..Y−1. "
         f"Random books: {r['seeds']} seeds, the same days and counts as the candidate's own trades, a random coin "
         "that passes the same gates (universe, price-jump guard, grade floor 50), the same slots, sizing and exits.", "",
         "## Results, 2018–2025", "",
         f"Bitcoin: Sharpe {_num(btc['sharpe'])}, max drawdown {_pct(btc['max_dd'])}.", ""]
    tab = []
    for key, lab in [*[(c.name, label(c)) for c in order], (WF_LABEL, WF_LABEL)]:
        x = rows[key]
        b = x["bar"]
        tab.append({"candidate": lab, "test 1 years": f"{b['test1']['n_years']}/8 {_yn(b['test1']['pass'])}",
                    "Sharpe": _num(b["test2"]["book_sharpe"]),
                    "random median Sharpe": _num(b["test1"]["whole_period_random_median_sharpe"]),
                    "max DD": _pct(b["test3"]["book_max_dd"]),
                    "vs BTC": f"Sharpe {_yn(b['test2']['pass'])}, DD {_yn(b['test3']['pass'])}",
                    "bar": b["verdict"]})
    L += _table(pd.DataFrame(tab))
    L += ["", "### Test 1 year by year (book Sharpe / random median)", ""]
    yt = []
    for key, lab in [*[(c.name, label(c)) for c in order], (WF_LABEL, WF_LABEL)]:
        d = rows[key]["bar"]["test1"]["detail"]
        yt.append({"candidate": lab if key == WF_LABEL else short(next(c for c in order if c.name == key)), **{str(y): f"{_num(d[y]['book_sharpe'])} / {_num(d[y]['random_median_sharpe'])}"
                                                      + (" ✓" if d[y]["pass"] else "") for y in TEST_YEARS}})
    L += _table(pd.DataFrame(yt))
    L += ["", "2022 is a bear year under regime A: the book holds cash, has no Sharpe, and the year counts as a fail "
              "for every candidate. So the best any candidate can do is 7 of 8.", "",
          f"Walk-forward choice picks: " + ", ".join(f"{y} {rows[WF_LABEL]['picks'][y].split('-r')[-1] if '-r' in rows[WF_LABEL]['picks'][y] else 'live'}"
                                                   for y in TEST_YEARS) + ".", "",
          "## Why the rankings barely differ", ""]
    cr = r["crowding"][LIVE.name]
    L += [f"The ranking only matters on days when more coins fire than the book can open. From 2018 to 2025 the "
          f"live rule opened trades on {cr['entry_days']} days. On {cr['choice_days']} of them more coins fired than "
          f"it opened, so the order chose ({cr['opened']} trades from {cr['candidates_on_entry_days']} candidates on "
          f"entry days). On {cr['full_days_with_candidates']} more bull days coins fired but every slot was full. "
          "Once a ranking picks a different coin, later free slots and exits differ too, so paths drift apart.", "",
          f"A second control shuffles the order of the fired coins at random ({r['shuffle_seeds']} seeds). Its median "
          f"whole-period Sharpe is {_num(r['shuffle_whole'])}. Years in which each candidate beats the shuffle median:", ""]
    L += _table(pd.DataFrame([{"candidate": short(c), "years above shuffle median": f"{rows[c.name]['years_vs_shuffle']}/8"}
                              for c in order]))
    L += ["", "This control is information, not part of the bar: it asks whether the order adds anything over a "
              "random order of the same breakouts.", "",
          f"## Robustness of the best candidate: {label(best)}", "",
          "Best = most test-1 years, then whole-period Sharpe. It is picked on the same 2018–2025 data it is judged on, "
          "so its numbers lean optimistic. Each check changes one setting from v1's checks.py and rebuilds the "
          f"{r['seeds']} random books under it. The rule is fixed (no re-pick).", ""]
    rt = []
    for x in rob:
        v1 = None
        if v1_checks:
            v1 = next((y for y in v1_checks["results"] if y["key"] == x["key"] and y["book"] == "frozen"), None)
        rt.append({"check": x["label"], "Sharpe": _num(x["sharpe"]), "max DD": _pct(x["max_dd"]),
                   "test 1": f"{_yn(x['test1'])} {x['test1_years']}/{len(x['years'])}",
                   "Sharpe > BTC": _yn(x["test2"]), "DD < BTC": _yn(x["test3"]), "bar": "yes" if x["all_pass"] else "no",
                   "live rule, v1 (test 1, Sharpe)": "n/a" if v1 is None else f"{v1['test1_years']}/{len(v1['years'])}, {_num(v1['sharpe'])}"})
    L += _table(pd.DataFrame(rt))
    L += ["", f"Test 1 passes in {rob_t1} of {len(rob)} checks; the full bar in {rob_all} of {len(rob)}.", "",
          "## Verdict", "",
          f"**Passes the bar: {'yes' if passes else 'no'}.**", ""]
    L += verdict_words(r, best, rob)
    L += ["", "## Notes", "",
          "- Within-day rank for (5): percentile rank among the coins that fired that day, for each of (1), (2) and (4); "
          "the mean skips a missing part. A fired coin with no score at all goes to the back of the queue.",
          "- (4) uses the median of `volume` (already USD) over 5 and 50 days. v1's ratio uses close × volume, which also "
          "rises with price; the breakout filter itself still uses v1's ratio, because the entry timing is fixed.",
          "- (3) grade is the daily Prism grade, 0..100, higher = healthier.",
          "- Random books keep the slot cap, as in v1. Trades still open on 2025-11-30 are marked at that close.",
          "- The year-switch simplification of v1 applies only to the walk-forward-choice row.",
          f"- Runtime: {r['runtime_main']:.0f} s for the candidates and controls, {r.get('runtime_robust', 0):.0f} s "
          "for the robustness checks."]
    path.write_text("\n".join(L) + "\n")


def verdict_words(r: dict, best: Config, rob: list[dict]) -> list[str]:
    rows = r["rows"]
    live = rows[LIVE.name]["bar"]
    b = rows[best.name]["bar"]
    wf = rows[WF_LABEL]["bar"]
    n_pass = [c for c in candidates() if rows[c.name]["bar"]["verdict"] == "yes"]
    L = [f"- Candidates that pass all three tests: {len(n_pass)} of {len(RANKS)}"
         + (" (" + ", ".join(LABELS[c.rank] for c in n_pass) + ")." if n_pass else "."),
         f"- Best candidate: {label(best)}, test 1 in {b['test1']['n_years']} of 8 years, Sharpe "
         f"{_num(b['test2']['book_sharpe'])} vs random median {_num(b['test1']['whole_period_random_median_sharpe'])}. "
         f"The live rule: {live['test1']['n_years']} of 8, Sharpe {_num(live['test2']['book_sharpe'])}.",
         f"- Walk-forward choice among the five: {wf['test1']['n_years']} of 8, Sharpe {_num(wf['test2']['book_sharpe'])}.",
         "- Every candidate keeps tests 2 and 3 (beats bitcoin on Sharpe and drawdown) because those come from the "
         "timing, exits and regime, which did not change."]
    worth = b["verdict"] == "yes" and sum(x["all_pass"] for x in rob) >= len(rob) - 2
    if worth:
        L.append(f"- **Worth spending the sealed forward sample on: yes**, for {label(best)} only, as one pre-registered test.")
    else:
        L.append("- **Worth spending the sealed forward sample on: no.** No ranking beats random choice steadily on "
                 "2018–2025, so a forward test would most likely confirm that and use up the only clean sample. "
                 "Keep the seal for a rule that first passes in-sample (for example a different entry filter, not a "
                 "different order).")
    return L


def main(out_dir: Path = OUT_DIR, workers: int | None = None, reuse: bool = False) -> None:
    workers = workers if workers is not None else max(1, min(6, (os.cpu_count() or 2) - 2))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if reuse and CACHE.exists():
        r = pickle.loads(CACHE.read_bytes())
    else:
        r = run(workers)
        best = best_candidate(r["rows"])
        t0 = time.time()
        r["robust"] = robustness(best, workers)
        r["runtime_robust"] = time.time() - t0
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_bytes(pickle.dumps(r))
    best = best_candidate(r["rows"])
    v1 = Path("reports/signals/research/checks.json")
    v1_checks = json.loads(v1.read_text()) if v1.exists() else None
    write_verdict(out / "verdict.md", r, best, r["robust"], v1_checks)
    slim = {k: {**v, "random_whole": None} for k, v in r["rows"].items()}
    (out / "results.json").write_text(json.dumps(_jsonable({
        "seal": str(SEAL_DATE.date()), "best": best.name, "rows": slim, "shuffle_median": r["shuffle_median"],
        "shuffle_whole": r["shuffle_whole"], "crowding": r["crowding"], "btc": r["btc"], "robust": r["robust"],
        "runtime_main": r["runtime_main"], "runtime_robust": r["runtime_robust"]}), indent=2, default=str))
    print(f"best {best.name}: {r['rows'][best.name]['bar']['verdict']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--reuse", action="store_true", help="rewrite the report from data/signals_v2/results.pkl")
    a = ap.parse_args()
    main(a.out, a.workers, a.reuse)
