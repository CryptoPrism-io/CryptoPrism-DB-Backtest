"""Robustness checks on the frozen rules and the walk-forward long-only book (`python -m signals.research --checks`).

Each check changes one setting, re-makes the walk-forward picks under it (long-only configs only,
because shorts do not ship), re-runs the frozen config under it, and puts both through the owner's
three bar tests with random controls built under the same setting. Sealed: only load() is called.
"""
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.metrics import metrics
from signals.data import SEAL_DATE, TOP_N, assert_sealed, load
from signals.features import features
from signals.research import (END, OUT_DIR, RANK_FUNDING, START, TEST_YEARS, _jsonable, _num, _pct, _table,
                              bar, btc_equity, chain, period_rows, walk_forward)
from signals.rules import KINDS
from signals.sim import Config, Result, simulate

SEEDS = range(200)
FILL_SEEDS = range(50)
BASE_COST = 0.002
TEST_START = pd.Timestamp(f"{TEST_YEARS[0]}-01-01")


@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    top_n: int = TOP_N
    cost: float = BASE_COST
    slots: int | None = None
    k: float | None = None  # walk-forward grid restricted to this k; the frozen config uses it
    floor: str = "any"  # "any", "none" or "50": the walk-forward grid's floors; frozen gets none/50
    leave_out: bool = False
    note: str = ""

    @property
    def sim_key(self) -> tuple:
        return (self.top_n, self.cost, self.slots)


SETTINGS = [
    Setting("base", "as tested"),
    Setting("k2", "trail k = 2", k=2.0),
    Setting("k4", "trail k = 4", k=4.0, note="k = 4 is outside the 180-config grid"),
    Setting("floor_none", "grade floor off", floor="none"),
    Setting("floor_50", "grade floor 50 on", floor="50", note="frozen config already has floor 50"),
    Setting("cost2", "costs doubled (0.4% per side)", cost=2 * BASE_COST),
    Setting("slots5", "book size 5 slots", slots=5),
    Setting("slots15", "book size 15 slots", slots=15),
    Setting("leave_out", "without the best year", leave_out=True),
    Setting("top50", "universe top 50", top_n=50),
    Setting("top150", "universe top 150", top_n=150),
]


def grid_configs(st: Setting) -> list[Config]:
    ks = (st.k,) if st.k is not None else (1.5, 2.0, 3.0)
    floors = {"any": (None, 50.0), "none": (None,), "50": (50.0,)}[st.floor]
    return [Config(r, e, k, f, "long") for r, e, k, f in product("ABC", (*KINDS, "ALL"), ks, floors)]


def frozen_for(st: Setting, base: Config) -> Config:
    floor = {"any": base.risk_floor, "none": None, "50": 50.0}[st.floor]
    return Config(base.regime, base.entry, st.k if st.k is not None else base.k, floor, base.book)


# workers -------------------------------------------------------------------------------------

_W: dict = {}


def _init(top_n: int) -> None:
    inp = load(top_n=top_n)
    _W["inp"], _W["feat"] = inp, features(inp)


def _real_task(cfgs: list[Config], cost: float, slots) -> list[tuple]:
    out = []
    for c in cfgs:
        r = simulate(_W["inp"], _W["feat"], c, START, END, funding=RANK_FUNDING, cost=cost, slots=slots)
        out.append((c, Result(r.equity[["ret", "turnover"]], r.trades, r.open_counts, c)))
    return out


def _random_task(cfg: Config, counts: pd.DataFrame, seeds: list[int], cost: float, slots) -> list[tuple]:
    return [(s, simulate(_W["inp"], _W["feat"], cfg, START, END, funding=RANK_FUNDING, cost=cost, slots=slots,
                         random_seed=s, open_counts=counts).equity[["ret", "turnover"]]) for s in seeds]


def _fill_task(cfg: Config, seeds: list[int], cost: float, slots) -> list[tuple]:
    out = []
    for s in seeds:
        r = simulate(_W["inp"], _W["feat"], cfg, START, END, funding=RANK_FUNDING, cost=cost, slots=slots,
                     fill_seed=s)
        out.append((s, r.equity[["ret", "turnover"]], int((r.trades["entry_date"] >= TEST_START).sum())))
    return out


def _map(ex, fn, tasks: list[tuple]) -> list:
    if ex is None:
        return [fn(*t) for t in tasks]
    return list(ex.map(fn, *zip(*tasks)))


# evaluation ----------------------------------------------------------------------------------

def cut(eq: pd.DataFrame, drop_year: int | None = None) -> pd.DataFrame:
    """The 2018-2025 slice; leave-out drops one calendar year (metrics read only `ret`)."""
    e = eq.loc[TEST_START:END]
    return e if drop_year is None else e[e.index.year != drop_year]


def best_year(eq: pd.DataFrame) -> int:
    s = {y: metrics(eq.loc[str(y)])["sharpe"] for y in TEST_YEARS}
    return max((y for y in s if not np.isnan(s[y])), key=lambda y: s[y])


def judge(book: pd.DataFrame, randoms: list[pd.DataFrame], btc: pd.DataFrame, leave_out: bool) -> dict:
    drop = best_year(book) if leave_out else None
    years = [y for y in TEST_YEARS if y != drop]
    b = bar(cut(book, drop), [cut(r, drop) for r in randoms], cut(btc, drop), years)
    m = metrics(cut(book, drop))
    return {"dropped_year": drop, "years": years, "test1_years": b["test1"]["n_years"], "test1_need": b["test1"]["need"],
            "test1": b["test1"]["pass"], "test2": b["test2"]["pass"], "test3": b["test3"]["pass"],
            "all_pass": b["verdict"] == "yes", "sharpe": m["sharpe"], "max_dd": m["max_dd"], "cagr": m["cagr"],
            "btc_sharpe": b["test2"]["btc_sharpe"], "btc_max_dd": b["test3"]["btc_max_dd"],
            "random_median_sharpe": b["test1"]["whole_period_random_median_sharpe"],
            "years_passed": b["test1"]["years_passed"],
            "yearly": {y: {"book": d["book_sharpe"], "random_median": d["random_median_sharpe"]}
                       for y, d in b["test1"]["detail"].items()}}


def median_book(books: list[pd.DataFrame]) -> pd.DataFrame:
    """The seed whose 2018-2025 Sharpe is the median one (lower middle on an even count)."""
    sh = [metrics(cut(b))["sharpe"] for b in books]
    return books[int(np.argsort(sh)[(len(sh) - 1) // 2])]


def run_checks(settings=SETTINGS, seeds=SEEDS, fill_seeds=FILL_SEEDS, workers: int = 1,
               frozen_base: Config = Config("A", "B", 3.0, 50.0, "long")) -> dict:
    seeds, fill_seeds = list(seeds), list(fill_seeds)
    runs, rand, fill = {}, {}, {}
    plans = {}
    btc = btc_equity(load())  # bitcoin's cleaned close does not depend on the universe size
    assert_sealed(btc)
    for top_n in sorted({s.top_n for s in settings}):
        group = [s for s in settings if s.top_n == top_n]
        if workers > 1:
            load(top_n=top_n)  # build the cache once here, so workers do not race to write it
        ex = ProcessPoolExecutor(workers, initializer=_init, initargs=(top_n,)) if workers > 1 else None
        try:
            if ex is None:
                _init(top_n)
            # phase 1: every real run the group needs, grouped so a worker builds each strength once
            need = {}
            for st in group:
                for c in grid_configs(st) + [frozen_for(st, frozen_base)]:
                    need.setdefault((st.cost, st.slots, c.entry, c.risk_floor), set()).add(c)
            tasks = [(sorted(cs, key=lambda c: c.name), cost, slots)
                     for (cost, slots, _, _), cs in need.items()
                     if any((top_n, cost, slots, c.name) not in runs for c in cs)]
            for (_, cost, slots), out in zip(tasks, _map(ex, _real_task, tasks)):
                for c, r in out:
                    runs[(top_n, cost, slots, c.name)] = r
            # walk-forward picks per setting
            for st in group:
                cfgs = grid_configs(st)
                sruns = {(c.name, RANK_FUNDING): runs[(*st.sim_key, c.name)] for c in cfgs}
                rows = [row for c in cfgs for row in period_rows(c, RANK_FUNDING, sruns[(c.name, RANK_FUNDING)])
                        if row["period"].startswith("2014-") and row["period"] != "2014-2025"]
                picks, book = walk_forward(pd.DataFrame(rows), sruns, long_only=True)
                plans[st.key] = (picks, book.equity)
            # phase 2: random books for every pick and frozen config, and the fill-all control
            rtasks = []
            for st in group:
                for c in {*plans[st.key][0].values(), frozen_for(st, frozen_base)}:
                    if (*st.sim_key, c.name, seeds[0]) in rand:
                        continue
                    counts = runs[(*st.sim_key, c.name)].open_counts
                    for i in range(0, len(seeds), 25):
                        rtasks.append((c, counts, seeds[i:i + 25], st.cost, st.slots))
                        rand.update({(*st.sim_key, c.name, s): None for s in seeds[i:i + 25]})
            for (c, _, _, cost, slots), out in zip(rtasks, _map(ex, _random_task, rtasks)):
                for s, eq in out:
                    rand[(top_n, cost, slots, c.name, s)] = eq
            if any(st.key == "base" for st in group) and fill_seeds:
                ftasks = [(frozen_base, fill_seeds[i:i + 10], BASE_COST, None) for i in range(0, len(fill_seeds), 10)]
                for out in _map(ex, _fill_task, ftasks):
                    for s, eq, n in out:
                        fill[s] = (eq, n)
        finally:
            if ex is not None:
                ex.shutdown()

    results = []
    for st in settings:
        picks, wf_eq = plans[st.key]
        wf_rand = [chain(picks, {c.name: rand[(*st.sim_key, c.name, s)] for c in picks.values()}) for s in seeds]
        fz = frozen_for(st, frozen_base)
        fz_eq = runs[(*st.sim_key, fz.name)].equity
        fz_rand = [rand[(*st.sim_key, fz.name, s)] for s in seeds]
        results.append({"key": st.key, "label": st.label, "note": st.note, "book": "walk-forward",
                        "config": ", ".join(sorted({c.name for c in picks.values()})),
                        "picks": {y: c.name for y, c in picks.items()},
                        **judge(wf_eq, wf_rand, btc, st.leave_out)})
        results.append({"key": st.key, "label": st.label, "note": st.note, "book": "frozen", "config": fz.name,
                        **judge(fz_eq, fz_rand, btc, st.leave_out)})

    entries = None
    base = next((st for st in settings if st.key == "base"), None)
    if base is not None and fill:
        fz_rand = [rand[(*base.sim_key, frozen_base.name, s)] for s in seeds]
        fz_eq = runs[(*base.sim_key, frozen_base.name)].equity
        fills = [fill[s][0] for s in fill_seeds]
        span = ((END - TEST_START).days + 1) / 365
        n_real = int((runs[(*base.sim_key, frozen_base.name)].trades["entry_date"] >= TEST_START).sum())
        rows = [("breakout entries (frozen config)", fz_eq, n_real / span, judge(fz_eq, fz_rand, btc, False)),
                (f"random entries, same count (median of {len(seeds)})", median_book(fz_rand), n_real / span,
                 judge(median_book(fz_rand), fz_rand, btc, False)),
                (f"fill every free slot, no signal (median of {len(fill_seeds)})", median_book(fills),
                 float(np.median([fill[s][1] for s in fill_seeds])) / span, judge(median_book(fills), fz_rand, btc, False))]
        entries = [{"label": lab, "key": "entries", "book": "frozen exits + regime", "config": frozen_base.name,
                    "note": "", "trades_per_year": tpy, "sharpe_2014_2025": metrics(eq)["sharpe"],
                    "seed_sharpes": None, **j} for lab, eq, tpy, j in rows]
        entries[1]["seed_sharpes"] = sorted(metrics(cut(r))["sharpe"] for r in fz_rand)
        entries[2]["seed_sharpes"] = sorted(metrics(cut(r))["sharpe"] for r in fills)
    return {"results": results, "entries": entries, "seeds": len(seeds), "fill_seeds": len(fill_seeds)}


# report --------------------------------------------------------------------------------------

def _yn(x: bool) -> str:
    return "pass" if x else "FAIL"


def _row(r: dict) -> dict:
    return {"check": r["label"], "book": r["book"], "config": r["config"],
            "Sharpe 2018–25": _num(r["sharpe"]), "max DD": _pct(r["max_dd"]),
            "test 1 (beat random)": f"{_yn(r['test1'])} {r['test1_years']}/{len(r['years'])}",
            "test 2 (Sharpe > BTC)": _yn(r["test2"]), "test 3 (DD < BTC)": _yn(r["test3"]),
            "bar": "yes" if r["all_pass"] else "no"}


def write_checks(path: Path, out: dict, runtime: float, workers: int) -> None:
    res, ent = out["results"], out["entries"]
    by = {(r["key"], r["book"]): r for r in res}
    rows = [_row(r) for r in res]
    if ent:
        for e in ent:
            row = _row(e)
            if e["label"].startswith("random"):
                row["test 1 (beat random)"] = "n/a (is the control)"
            rows.append(row)
    L = ["# Trading signals research: robustness checks", "",
         f"Data sealed at {SEAL_DATE.date()}. Each check changes one setting. The walk-forward long-only book "
         "is re-picked each year under that setting, and the frozen config (A-B-k3-f50-L) is re-run under it. "
         f"Random controls ({out['seeds']} seeds) are rebuilt under the same setting. Bitcoin is the same in every row. "
         "Test 1 needs the book to beat the random median in all but 2 of the years tested.", ""]
    L += _table(pd.DataFrame(rows))
    L += ["", "## What holds and what breaks", ""]
    bar_path = path.parent / "bar.json"
    L += reading(by, ent, json.loads(bar_path.read_text()) if bar_path.exists() else None)
    L += ["", "## Notes", "",
          "- k = 4 is outside the 180-config grid. Its walk-forward pool is the 30 long-only configs with k = 4.",
          "- k = 2, floor off and floor on re-pick from the long-only configs with that value only. "
          "For the frozen config, floor on is the config as tested.",
          "- Book size scales the regime's slot count: 5 or 15 instead of 10 (regime B's high-volatility halving keeps its ratio).",
          "- Without the best year: the year with the highest Sharpe for that book is removed from the book, the "
          "random books and bitcoin, and the tests run on the 7 years left (test 1 then needs 5).",
          "- Universe top 50 and top 150 rebuild the daily universe by 30-day median dollar volume (same rule as top 100).",
          f"- Random entries: the frozen config's real run sets how many trades open each day; each random book opens "
          "that many random coins that pass the same gates, with the same sizing and exits. The row shows the seed "
          "with the median Sharpe.",
          f"- Fill every free slot: no entry signal. Each day every free slot opens a random coin that passes the "
          f"same gates (universe, price-jump guard, grade floor 50), with the same sizing, stops, trail, regime and "
          f"exits. {out['fill_seeds']} seeds; the row shows the median one. Its test 1 is against the same random "
          "median as the frozen config.",
          f"- Runtime: {runtime:.0f} s with {workers} workers."]
    path.write_text("\n".join(L) + "\n")


def reading(by: dict, ent, bar: dict | None = None) -> list[str]:
    L = []
    held1 = [k for (k, b), r in by.items() if r["test1"]]
    b23 = [(k, b) for (k, b), r in by.items() if not (r["test2"] and r["test3"])]
    L.append(f"- Tests 2 and 3 (beat bitcoin on Sharpe and drawdown) hold in "
             f"{len(by) - len(b23)} of {len(by)} rows." +
             ("" if not b23 else " They break in: " + "; ".join(f"{by[x]['label']} ({x[1]})" for x in b23) + "."))
    wf1 = [by[(k, b)] for (k, b) in by if b == "walk-forward" and by[(k, b)]["test1"]]
    fz1 = [by[(k, b)] for (k, b) in by if b == "frozen" and by[(k, b)]["test1"]]
    L.append(f"- Test 1 (beat the random median year by year) passes for the walk-forward book in "
             f"{len(wf1)} of {sum(1 for _, b in by if b == 'walk-forward')} checks"
             + (": " + ", ".join(r["label"] for r in wf1) if wf1 else "")
             + f"; for the frozen config in {len(fz1)} of {sum(1 for _, b in by if b == 'frozen')}"
             + (": " + ", ".join(r["label"] for r in fz1) if fz1 else "") + ".")
    yes = [f"{r['label']} ({r['book']})" for r in by.values() if r["all_pass"]]
    L.append("- Full bar passed in: " + (", ".join(yes) if yes else "no check") + ".")
    if len(yes) == 1:
        L.append(f"- One pass in {len(by)} rows, on a setting that fails for the frozen config, is not a sign of a "
                 "robust edge. Trying the bar many ways makes one pass likely by luck.")
    if ent:
        f, r, a = ent
        beat = float(np.mean(np.asarray(r["seed_sharpes"]) < f["sharpe"]))
        L += ["", "### Is the edge in the entries or in the exits and regime? (frozen config, in-sample)", "",
              f"- All three rows keep the frozen config's exits, stops, sizing and BTC regime; only the entry changes.",
              f"- Random entries (same day and count as the real trades, random coin) score Sharpe {_num(r['sharpe'])} "
              f"with drawdown {_pct(r['max_dd'])}. In this in-sample run that beats bitcoin ({_num(f['btc_sharpe'])}, "
              f"{_pct(f['btc_max_dd'])}).",
              f"- Filling every free slot with no signal trades {a['trades_per_year']:.0f} times a year instead of "
              f"{f['trades_per_year']:.0f} and drops to Sharpe {_num(a['sharpe'])}, drawdown {_pct(a['max_dd'])}.",
              f"- Breakout entries score {_num(f['sharpe'])} and beat {beat:.0%} of the {len(r['seed_sharpes'])} random "
              f"books over the whole period, but only {f['test1_years']} of 8 single years.",
              "- Reading, in-sample: the frozen config was picked as the best of 180 by Sharpe over 2014–2025, "
              "which includes every test year, so its breakout days are chosen in-sample and these rows are not "
              f"out-of-sample evidence. Within it, filling every slot scores {_num(a['sharpe'])}, below BTC; random "
              f"coins on its breakout days score {_num(r['sharpe'])}; its own coins add about "
              f"{f['sharpe'] - r['sharpe']:.1f} Sharpe more, not steadily from year to year. Part of the fill row's "
              f"drop is cost: it trades about {a['trades_per_year'] / max(f['trades_per_year'], 1):.0f}x more."]
        if bar:
            t1, t2, t3 = bar["test1"], bar["test2"], bar["test3"]
            L.append(
                "- Out of sample: the walk-forward random books copy the walk-forward picks' breakout days. Their "
                f"whole-period median Sharpe is {_num(t1['whole_period_random_median_sharpe'])} "
                f"({_num(bar['uncapped_check']['whole_period_random_median_sharpe'])} without the slot cap), about "
                f"bitcoin's {_num(t2['btc_sharpe'])}. So breakout timing alone is not shown to beat bitcoin on Sharpe. "
                f"The walk-forward book scores {_num(t2['book_sharpe'])} with drawdown {_pct(t3['book_max_dd'])} "
                f"against bitcoin's {_pct(t3['btc_max_dd'])}, but its coins beat the random median in only "
                f"{t1['n_years']} of {len(t1['detail'])} years.")
    return L


def main(out_dir: Path = OUT_DIR, settings=SETTINGS, seeds=SEEDS, fill_seeds=FILL_SEEDS,
         workers: int | None = None) -> dict:
    t0 = time.time()
    workers = workers if workers is not None else max(1, min(6, (os.cpu_count() or 2) - 2))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fr = out / "frozen_rules.json"
    base = Config("A", "B", 3.0, 50.0, "long")
    if fr.exists():
        d = json.loads(fr.read_text())
        base = Config(d["regime"], d["entry"], float(d["k"]), d["risk_floor"], d["book"])
    res = run_checks(settings, seeds, fill_seeds, workers, base)
    runtime = time.time() - t0
    write_checks(out / "checks.md", res, runtime, workers)
    (out / "checks.json").write_text(json.dumps(_jsonable({**res, "runtime_seconds": runtime, "workers": workers,
                                                           "frozen": base.name, "seal": str(SEAL_DATE.date())}),
                                                indent=2))
    print(f"checks done in {runtime:.0f} s")
    return {**res, "runtime": runtime}
