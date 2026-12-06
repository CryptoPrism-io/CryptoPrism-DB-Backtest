"""The full grid, walk-forward selection, random controls, the owner's bar and the verdict.

Every config runs once over 2014-01-01..2025-11-30 on the sealed load. Per-year and pooled metrics
are cut from that one equity curve. Nothing here caches results: `python -m signals.research`
re-runs everything from the (cached) inputs, so a change in sim.py needs only one command.
"""
import argparse
import inspect
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.metrics import COLUMNS, metrics
from signals.data import SEAL_DATE, assert_sealed, load
from signals.features import features
from signals.rules import KINDS, entries
from signals.sim import Config, Result, simulate

START, END = pd.Timestamp("2014-01-01"), SEAL_DATE
YEARS = list(range(2014, 2026))
TEST_YEARS = list(range(2018, 2026))
FUNDINGS = (0.0, 0.10, 0.30)
RANK_FUNDING = 0.10
SEEDS = range(200)
OUT_DIR = Path("reports/signals/research")
BTC = "bitcoin"
BAR_TEXT = """For the walk-forward selected book:
1. Sharpe above the C2-style random median in ≥ 6 of 8 years;
2. whole-period Sharpe > BTC buy-and-hold;
3. whole-period max drawdown smaller than BTC's.

Shorts ship only if the long+short selected book beats the long-only selected book on whole-period Sharpe."""


@dataclass(frozen=True)
class Window:
    """The sealed span a research run covers and the years its walk-forward book is tested on.
    The default is the original research; the monthly re-research rolls `end` forward."""
    start: pd.Timestamp = START
    end: pd.Timestamp = END
    test_years: tuple = tuple(TEST_YEARS)

    @property
    def years(self) -> list[int]:
        return list(range(self.start.year, self.end.year + 1))

    @property
    def whole(self) -> str:
        return f"{self.start.year}-{self.end.year}"

    @property
    def tested(self) -> str:
        return f"{self.test_years[0]}-{self.end.year}"

    def train_period(self, year: int) -> str:
        return f"{self.start.year}-{year - 1}"


DEFAULT = Window()


def all_configs() -> list[Config]:
    return [Config(r, e, k, f, b) for r, e, k, f, b in
            product("ABC", (*KINDS, "ALL"), (1.5, 2.0, 3.0), (None, 50.0), ("long", "long_short"))]


def periods(w: Window = DEFAULT) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]:
    """(label, start, end): single years, the training windows 2014..Y-1, and the two whole periods."""
    ts = pd.Timestamp
    out = [(str(y), max(ts(f"{y}-01-01"), w.start), min(ts(f"{y}-12-31"), w.end)) for y in w.years]
    out += [(w.train_period(y + 1), w.start, ts(f"{y}-12-31")) for y in range(w.test_years[0] - 1, w.test_years[-1])]
    out += [(w.whole, w.start, w.end), (w.tested, ts(f"{w.test_years[0]}-01-01"), w.end)]
    return out


def train_period(year: int, w: Window = DEFAULT) -> str:
    return w.train_period(year)


def _cfg_cols(cfg: Config) -> dict:
    cols = {"config": cfg.name, "regime": cfg.regime, "entry": cfg.entry, "k": cfg.k,
            "risk_floor": np.nan if cfg.risk_floor is None else cfg.risk_floor, "book": cfg.book}
    return cols if cfg.rank is None else {**cols, "rank": cfg.rank}


def config_of(row) -> Config:
    floor = None if pd.isna(row["risk_floor"]) else float(row["risk_floor"])
    rank = row.get("rank")
    rank = None if rank is None or pd.isna(rank) else str(rank)
    return Config(row["regime"], row["entry"], float(row["k"]), floor, row["book"], rank)


def period_rows(cfg: Config, funding: float, res: Result, w: Window = DEFAULT) -> list[dict]:
    """One row per period, each cut from the single full-run equity curve."""
    eq, tr = res.equity, res.trades
    rows = []
    for label, a, b in periods(w):
        cut = eq.loc[a:b]
        t = tr[(tr["entry_date"] >= a) & (tr["entry_date"] <= b)]
        m = metrics(cut) if len(cut) else {c: np.nan for c in COLUMNS}
        rows.append({**_cfg_cols(cfg), "funding": funding, "period": label, "start": a.date().isoformat(),
                     "end": b.date().isoformat(), **m, "trades": len(t),
                     "long_trades": int((t["side"] == "long").sum()), "short_trades": int((t["side"] == "short").sum())})
    return rows


# workers -------------------------------------------------------------------------------------

_W: dict = {}


def _init_worker() -> None:
    inp = load()
    _W["inp"], _W["feat"] = inp, features(inp)


def _set_inputs(inp, feat) -> None:
    _W["inp"], _W["feat"] = inp, feat


def _grid_task(cfgs: list[Config], w: Window = DEFAULT) -> list[tuple]:
    """Long-only books ignore funding, so they run once and are copied across funding levels."""
    out = []
    for cfg in cfgs:
        fundings = FUNDINGS if cfg.book == "long_short" else (None,)
        for f in fundings:
            res = simulate(_W["inp"], _W["feat"], cfg, w.start, w.end, funding=f or 0.0)
            for fund in (FUNDINGS if f is None else (f,)):
                out.append((cfg, fund, res, period_rows(cfg, fund, res, w)))
    return out


def _random_task(cfg: Config, counts: pd.DataFrame, seeds: list[int], kw: dict, w: Window = DEFAULT) -> list[tuple]:
    out = []
    for s in seeds:
        res = simulate(_W["inp"], _W["feat"], cfg, w.start, w.end, funding=RANK_FUNDING, random_seed=s,
                       open_counts=counts, **kw)
        got = res.trades.groupby(["entry_date", "side"]).size().unstack(fill_value=0)
        got = got.reindex(index=counts.index, columns=["long", "short"], fill_value=0)
        short = (counts - got).clip(lower=0).sum(axis=1)
        out.append((s, res.equity[["ret", "turnover"]], short.groupby(short.index.year).sum().to_dict()))
    return out


def _map(fn, tasks: list[tuple], workers: int, share: tuple | None = None) -> list:
    """share=(inp, feat) hands the caller's inputs to the workers; without it each worker reloads the
    sealed research load (inputs built elsewhere, such as from the database, are not on disk)."""
    if workers <= 1:
        return [fn(*t) for t in tasks]
    init, args = (_init_worker, ()) if share is None else (_set_inputs, share)
    with ProcessPoolExecutor(workers, initializer=init, initargs=args) as ex:
        return list(ex.map(fn, *zip(*tasks)))


# grid ----------------------------------------------------------------------------------------

def run_grid(inp, feat, configs: list[Config] | None = None, workers: int = 1, w: Window = DEFAULT,
             share: bool = False):
    """Grid table (one row per config, funding and period) and the full runs keyed (name, funding).

    With workers > 1 each worker reloads the sealed inputs itself (load() + features()), unless
    share is set: then the workers get inp and feat.
    """
    _set_inputs(inp, feat)
    configs = all_configs() if configs is None else configs
    groups: dict = {}
    for c in configs:  # one task per entry rule and floor, so each worker builds those strengths once
        groups.setdefault((c.entry, c.risk_floor), []).append(c)
    rows, runs = [], {}
    for chunk in _map(_grid_task, [(g, w) for g in groups.values()], workers, (inp, feat) if share else None):
        for cfg, fund, res, r in chunk:
            runs[(cfg.name, fund)] = res
            rows += r
    grid = pd.DataFrame(rows).sort_values(["config", "funding", "start", "end"], ignore_index=True)
    return grid, runs


# selection -----------------------------------------------------------------------------------

def _ranked(grid: pd.DataFrame, period: str, funding: float, long_only: bool) -> pd.DataFrame:
    g = grid[(grid["period"] == period) & np.isclose(grid["funding"], funding)]
    if long_only:
        g = g[g["book"] == "long"]
    g = g.dropna(subset=["sharpe"])
    # best Sharpe first, ties by config name
    return g.assign(_neg=-g["sharpe"]).sort_values(["_neg", "config"]).drop(columns="_neg")


def pick_for_year(grid: pd.DataFrame, year: int, long_only: bool, funding: float = RANK_FUNDING,
                  w: Window = DEFAULT) -> Config:
    """The config with the best pooled with-cost Sharpe over 2014..year-1."""
    g = _ranked(grid, w.train_period(year), funding, long_only)
    if g.empty:
        raise ValueError(f"no config has a Sharpe over {w.train_period(year)}")
    return config_of(g.iloc[0])


def chain(picks: dict[int, Config], frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Year Y's daily rows come from Y's pick; equity restarts from 100 at the first chained day."""
    parts = [frames[picks[y].name].loc[str(y)] for y in sorted(picks)]
    df = pd.concat(parts)[["ret", "turnover"] + (["cash"] if "cash" in parts[0] else [])]
    return df.assign(equity=100.0 * (1.0 + df["ret"]).cumprod())


def walk_forward(grid: pd.DataFrame, runs: dict, long_only: bool = False, funding: float = RANK_FUNDING,
                 years=None, w: Window = DEFAULT) -> tuple[dict[int, Config], Result]:
    """Yearly picks and the chained selected book.

    Simplification: the book takes each pick's returns from that pick's own full run, so a pick's
    open trades carry across the year boundary instead of being closed or handed over.
    """
    years = w.test_years if years is None else years
    picks = {y: pick_for_year(grid, y, long_only, funding, w) for y in years}
    frames = {c.name: runs[(c.name, funding)].equity for c in picks.values()}
    eq = chain(picks, frames)
    trades, counts = [], []
    for y, c in picks.items():
        r = runs[(c.name, funding)]
        t = r.trades[r.trades["entry_date"].dt.year == y]
        trades.append(t.assign(config=c.name, pick_year=y))
        counts.append(r.open_counts.loc[str(y)])
    return picks, Result(eq, pd.concat(trades, ignore_index=True), pd.concat(counts), None)


def frozen_rules(grid: pd.DataFrame, allow_shorts: bool = True, funding: float = RANK_FUNDING,
                 w: Window = DEFAULT) -> Config:
    """The config with the best with-cost Sharpe over the whole window, 2014..2025 by default
    (long-only unless shorts ship). It only picks; main() is the one place that writes the file."""
    g = _ranked(grid, w.whole, funding, long_only=not allow_shorts)
    return config_of(g.iloc[0])


# controls and the bar ------------------------------------------------------------------------

def slot_cap_supported() -> bool:
    return "random_slot_cap" in inspect.signature(simulate).parameters


def controls(inp, feat, picks: dict[int, Config], runs: dict | None = None, seeds=SEEDS,
             workers: int = 1, chunk: int = 25, slot_cap: bool | None = None, w: Window = DEFAULT,
             share: bool = False) -> list[Result]:
    """One chained random book per seed: year Y comes from a random run of Y's pick (same counts).

    Each random run covers the full period with the pick's real open_counts; its year-Y rows are
    used. Each Result carries the slot shortfall per year in `shortfall_by_year`. slot_cap=None
    keeps the simulator's default; True/False passes random_slot_cap.
    """
    kw = {} if slot_cap is None else {"random_slot_cap": slot_cap}
    _set_inputs(inp, feat)
    seeds = list(seeds)
    uniq = {c.name: c for c in picks.values()}
    counts = {}
    for name, c in uniq.items():
        r = runs.get((name, RANK_FUNDING)) if runs else None
        counts[name] = (r if r is not None else simulate(inp, feat, c, w.start, w.end, funding=RANK_FUNDING)).open_counts
    tasks = [(c, counts[n], seeds[i:i + chunk], kw, w) for n, c in uniq.items() for i in range(0, len(seeds), chunk)]
    by = {}
    for (c, *_), out in zip(tasks, _map(_random_task, tasks, workers, (inp, feat) if share else None)):
        for s, eq, short in out:
            by[(c.name, s)] = (eq, short)
    books = []
    for s in seeds:
        eq = chain(picks, {n: by[(n, s)][0] for n in uniq})
        short = {y: int(by[(picks[y].name, s)][1].get(y, 0)) for y in picks}
        want = {y: int(counts[picks[y].name].loc[str(y)].to_numpy().sum()) for y in picks}
        res = Result(eq, pd.DataFrame(), pd.DataFrame(), None, shortfall=sum(short.values()))
        res.shortfall_by_year, res.wanted_by_year, res.seed = short, want, s
        books.append(res)
    return books


def btc_equity(inp, start=TEST_YEARS[0], end=END) -> pd.DataFrame:
    """Bitcoin buy-and-hold on the cleaned close, no costs; day one is measured from the prior close."""
    c = inp.close_c[BTC].ffill()
    ret = c.pct_change().loc[f"{start}-01-01":end].fillna(0.0)
    return pd.DataFrame({"ret": ret, "turnover": 0.0, "equity": 100.0 * (1.0 + ret).cumprod()})


def yearly_sharpe(eq: pd.DataFrame, years=TEST_YEARS) -> dict[int, float]:
    return {y: metrics(eq.loc[str(y)])["sharpe"] for y in years}


def shorts_ship(long_only_book: pd.DataFrame, long_short_book: pd.DataFrame) -> dict:
    a, b = metrics(long_only_book)["sharpe"], metrics(long_short_book)["sharpe"]
    return {"ship": bool(b > a), "long_only_sharpe": a, "long_short_sharpe": b}


def bar(book: pd.DataFrame, randoms: list[pd.DataFrame], btc: pd.DataFrame, years=TEST_YEARS) -> dict:
    """The owner's three tests on the selected book; 'yes' only if all three pass."""
    mine = yearly_sharpe(book, years)
    rand = [yearly_sharpe(r, years) for r in randoms]
    detail, passed = {}, []
    for y in years:
        vals = [r[y] for r in rand if not np.isnan(r[y])]
        med = float(np.median(vals)) if vals else float("nan")
        ok = bool(mine[y] > med)  # NaN -> False
        detail[y] = {"book_sharpe": mine[y], "random_median_sharpe": med, "pass": ok}
        if ok:
            passed.append(y)
    need = len(years) - 2
    t1 = len(passed) >= need
    mb, mbtc = metrics(book), metrics(btc)
    t2 = bool(mb["sharpe"] > mbtc["sharpe"])
    t3 = bool(mb["max_dd"] > mbtc["max_dd"])  # drawdowns are negative: larger = smaller loss
    whole_rand = [metrics(r)["sharpe"] for r in randoms]
    return {
        "test1": {"pass": t1, "years_passed": passed, "n_years": len(passed), "need": need, "detail": detail,
                  "whole_period_random_median_sharpe": float(np.nanmedian(whole_rand)) if randoms else np.nan},
        "test2": {"pass": t2, "book_sharpe": mb["sharpe"], "btc_sharpe": mbtc["sharpe"]},
        "test3": {"pass": t3, "book_max_dd": mb["max_dd"], "btc_max_dd": mbtc["max_dd"]},
        "verdict": "yes" if t1 and t2 and t3 else "no",
    }


# trade stats ---------------------------------------------------------------------------------

def attribute_rules(inp, feat, trades: pd.DataFrame, floors: dict[str, float | None]) -> pd.Series:
    """Which single rule drove each trade: the config's own rule, or for ALL the rule with the
    highest daily pct rank at the signal close (the day before entry), which is how ALL ranks."""
    rule = trades["entry"].copy()
    sub = trades[trades["entry"] == "ALL"]
    if sub.empty:
        return rule
    cache = {}
    for (side, cfg), grp in sub.groupby(["side", "config"]):
        floor = floors[cfg] if side == "long" else None
        key = (side, floor)
        if key not in cache:
            cache[key] = {k: entries(feat, inp, k, side, floor).rank(axis=1, pct=True) for k in KINDS}
        sig = grp["entry_date"] - pd.Timedelta(days=1)
        best = []
        for d, slug in zip(sig, grp["slug"]):
            vals = {k: cache[key][k].at[d, slug] if d in cache[key][k].index else np.nan for k in KINDS}
            vals = {k: v for k, v in vals.items() if not np.isnan(v)}
            best.append(max(vals, key=lambda k: (vals[k], -KINDS.index(k))) if vals else "ALL?")
        rule.loc[grp.index] = best
    return rule


def entry_stats(trades: pd.DataFrame, years_by_source: dict[str, float]) -> pd.DataFrame:
    t = trades.copy()
    held = (t["exit_date"].fillna(END) - t["entry_date"]).dt.days
    t = t.assign(win=t["pnl"] > 0, held=held)
    g = t.groupby(["source", "rule", "side"])
    out = g.agg(trades=("pnl", "size"), win_rate=("win", "mean"), avg_r=("r_multiple", "mean"),
                avg_hold_days=("held", "mean")).reset_index()
    out["trades_per_year"] = out["trades"] / out["source"].map(years_by_source)
    return out


def coin_counts(inp) -> pd.DataFrame:
    u = inp.universe.loc[START:END].sum(axis=1)
    g = u.groupby(u.index.year)
    return pd.DataFrame({"mean": g.mean().round(1), "min": g.min(), "max": g.max(),
                         "days_with_none": g.apply(lambda s: int((s == 0).sum()))}).rename_axis("year")


# verdict -------------------------------------------------------------------------------------

def _pct(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{100 * x:.1f}%"


def _num(x) -> str:
    return "n/a" if x is None or pd.isna(x) else f"{x:.2f}"


def _table(df: pd.DataFrame) -> list[str]:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join(map(str, r)) + " |")
    return lines


def write_verdict(path: Path, s: dict) -> None:
    b, sh = s["bar"], s["shorts"]
    L = [f"# Trading signals research: verdict", "",
         f"**Do the signals pass the bar on 2018–2025: {b['verdict']}**", "",
         f"The book that was tested is the walk-forward **{s['shipped_label']}** book. "
         f"Data is sealed at {SEAL_DATE.date()}. Nothing after that date was read.", "",
         "## The bar (verbatim)", "", BAR_TEXT, "",
         "## Test 1: beat the random median, year by year", "",
         f"Passed in {b['test1']['n_years']} of {len(TEST_YEARS)} years. "
         f"It needs {b['test1']['need']}. **{'Pass' if b['test1']['pass'] else 'Fail'}.**", "",
         "Each random book uses the same yearly pick and opens a random eligible coin each time the real "
         "book opens a trade (200 seeds).", "",
         "| Year | Pick | Book Sharpe | Random median | Pass | Random slots short (avg of 200) |", "|---|---|---|---|---|---|"]
    for y in TEST_YEARS:
        d = b["test1"]["detail"][y]
        L.append(f"| {y} | {s['picks'][y].name} | {_num(d['book_sharpe'])} | {_num(d['random_median_sharpe'])} "
                 f"| {'yes' if d['pass'] else 'no'} | {s['shortfall'][y]['avg']:.0f} of {s['shortfall'][y]['want']} |")
    flat = [y for y in TEST_YEARS if pd.isna(b["test1"]["detail"][y]["book_sharpe"])]
    if flat:
        L += ["", f"In {', '.join(map(str, flat))} the book had no daily returns to measure: it held cash all year "
              "(a bear regime for a long-only book). A Sharpe of n/a is not above the random median, so the year "
              "counts as a fail."]
    L += ["", f"Whole period: book Sharpe {_num(b['test2']['book_sharpe'])}, "
              f"random median {_num(b['test1']['whole_period_random_median_sharpe'])}.", "",
          "Slot shortfall: a random trade can end at a different time than the real one. So on some days the "
          "random book has no free slot and opens fewer trades than the real book did. The column above "
          "shows how many trades were missed, on average.", "",
          ]
    u = s.get("uncapped")
    if u is None:
        L += ["Check run without the random slot cap: not run (this simulator has no random_slot_cap option).", ""]
    else:
        L += ["Check run without the random slot cap (random books open every wanted trade). It does not "
              "change the bar; it shows how much the cap moves the random median.", "",
              "| Year | Book Sharpe | Random median, capped | Random median, uncapped | Beats uncapped |",
              "|---|---|---|---|---|"]
        for y in TEST_YEARS:
            d = b["test1"]["detail"][y]
            L.append(f"| {y} | {_num(d['book_sharpe'])} | {_num(d['random_median_sharpe'])} "
                     f"| {_num(u[y]['random_median_sharpe'])} | {'yes' if u[y]['pass'] else 'no'} |")
        L += ["", f"Without the cap the book beats the random median in {u['n_years']} of {len(TEST_YEARS)} years. "
              f"Whole-period uncapped random median Sharpe {_num(u['whole_period_random_median_sharpe'])}.", ""]
    L += ["## Test 2: whole-period Sharpe above bitcoin", "",
          f"Book {_num(b['test2']['book_sharpe'])}, bitcoin {_num(b['test2']['btc_sharpe'])}. "
          f"**{'Pass' if b['test2']['pass'] else 'Fail'}.**", "",
          "## Test 3: whole-period max drawdown smaller than bitcoin's", "",
          f"Book {_pct(b['test3']['book_max_dd'])}, bitcoin {_pct(b['test3']['btc_max_dd'])}. "
          f"**{'Pass' if b['test3']['pass'] else 'Fail'}.**", "",
          "Bitcoin buy-and-hold uses the cleaned close from 2018-01-01 to 2025-11-30, with no costs.", "",
          "## Book summary, 2018–2025", ""]
    L += _table(s["summary"])
    L += ["", "## Yearly picks", "",
          "Each year's pick is the config with the best with-cost Sharpe on all days from 2014-01-01 to the end of "
          "the year before, at 10% short funding. The Sharpe is pooled over those days, not a mean of yearly "
          "Sharpes. Ties go to the config name.", "",
          "| Year | Long+short pick | Train Sharpe | Long-only pick | Train Sharpe |", "|---|---|---|---|---|"]
    for y in TEST_YEARS:
        L.append(f"| {y} | {s['picks_ls'][y].name} | {_num(s['train_sharpe'][(y, s['picks_ls'][y].name)])} "
                 f"| {s['picks_l'][y].name} | {_num(s['train_sharpe'][(y, s['picks_l'][y].name)])} |")
    L += ["", "Config names read regime-entry-k-floor-book. For example `C-B-k2-fnone-L` is regime C, "
              "breakout entries, trail at 2 ATR, no grade floor, long only.", "",
          "## Long-only vs long+short", "",
          f"Long-only book Sharpe {_num(sh['long_only_sharpe'])}. Long+short book Sharpe {_num(sh['long_short_sharpe'])}. "
          + ("Long+short is higher, so **shorts ship**." if sh["ship"] else
             "Long+short is not higher, so **shorts do not ship**."), "",
          "## Funding sensitivity", "",
          "Shorts pay a daily funding cost. Long-only books do not change with it.", ""]
    L += ["Each row re-ranks the yearly picks at that funding level, so the picks can differ between rows.", ""]
    L += _table(s["funding"])
    L += ["", "## Top 10 and bottom 10 configs", "",
          f"Ranked by with-cost Sharpe on 2014-01-01..2025-11-30 at 10% funding. All {s['n_configs']} configs "
          "at all three funding levels are in grid.csv.", "", "### Top 10", ""]
    L += _table(s["top"])
    L += ["", "### Bottom 10", ""]
    L += _table(s["bottom"])
    L += ["", "## Trades by entry rule and side", "",
          "`frozen` is the frozen config over 2014-01-01..2025-11-30. `picks` is the trades each yearly pick "
          "opened in its own year (2018–2025). For an ALL config, a trade is counted under the single rule with "
          "the highest daily rank on the signal day. Win = net P&L above zero. R = gross P&L over the initial risk.", ""]
    L += _table(s["entry_stats"])
    L += ["", "Every pick and the frozen config use rule B, so only B shows above. The best config for each "
              "entry rule, over 2014-01-01..2025-11-30 at 10% funding:", ""]
    L += _table(s["best_by_entry"])
    L += ["", "Trades of those same best configs, 2014-01-01..2025-11-30, long and short apart. Win = net P&L above "
              "zero. R = gross P&L over the initial risk. An ALL config's trades are counted under ALL.", ""]
    L += _table(s["best_stats"])
    L += ["", "## Coins in the universe per year", "",
          "Before late 2017 there are fewer than 100 graded coins. So the early training years are thin.", ""]
    L += _table(s["coins"].reset_index())
    fr = s["frozen"]
    L += ["", "## Frozen rules", "",
          f"`{fr.name}`: regime {fr.regime}, entry {fr.entry}, trail k = {fr.k:g} ATR, "
          f"grade floor {'none' if fr.risk_floor is None else f'{fr.risk_floor:g}'}, "
          f"book {'long only' if fr.book == 'long' else 'long+short'}.", "",
          f"It is the best with-cost Sharpe on 2014-01-01..2025-11-30 at 10% funding among "
          f"{'all configs' if sh['ship'] else 'long-only configs (shorts do not ship)'}. "
          f"Sharpe {_num(s['frozen_metrics']['sharpe'])}, CAGR {_pct(s['frozen_metrics']['cagr'])}, "
          f"max drawdown {_pct(s['frozen_metrics']['max_dd'])}. "
          "These rules go to the forward sample unchanged.", "",
          "## What was not tested", "",
          "- Any rule, parameter or filter outside the 180 configs.",
          "- Other cost levels. Fees and slippage are fixed at 0.2% per side.",
          "- Other slot counts, risk per trade, notional caps or gross caps.",
          "- Coins outside the daily top 100, and intraday data.",
          "- The forward sample (1 Dec 2025 onward). It stays sealed until Task 7.",
          "- Random controls for the frozen config. The bar uses the walk-forward book only.", "",
          "## Known simplifications", "",
          "- **Year switch.** The selected book takes year Y's daily returns from the pick's own full run. "
          "So trades open on 31 December carry into the next year inside the old pick's run, and the new pick "
          "starts with whatever its own run held. A real switch would close or keep positions at the year boundary.",
          "- **Random slot shortfall.** Random books keep the slot cap, so they open a few fewer trades than "
          "the real book (see Test 1).",
          "- Random books use 10% funding, the same as the selected book.",
          "- Trades still open on 2025-11-30 are marked at that close with no exit cost.", "",
          f"Runtime: {s['runtime']:.0f} s for the grid, picks, {len(SEEDS)}-seed controls and files."]
    path.write_text("\n".join(L) + "\n")


# CLI -----------------------------------------------------------------------------------------

def _summary_row(name: str, eq: pd.DataFrame) -> dict:
    m = metrics(eq)
    return {"book": name, "sharpe": _num(m["sharpe"]), "cagr": _pct(m["cagr"]), "vol": _pct(m["vol"]),
            "max_dd": _pct(m["max_dd"]), "end_value": f"{100 * float(np.prod(1 + eq['ret'])):.0f}"}


def _fmt_stats(stats: pd.DataFrame) -> pd.DataFrame:
    return stats.assign(win_rate=stats["win_rate"].map(_pct), avg_r=stats["avg_r"].map(_num),
                        avg_hold_days=stats["avg_hold_days"].map(lambda x: f"{x:.1f}"),
                        trades_per_year=stats["trades_per_year"].map(lambda x: f"{x:.1f}"))


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o


def main(out_dir: Path = OUT_DIR, configs: list[Config] | None = None, seeds=SEEDS, workers: int | None = None) -> dict:
    t0 = time.time()
    workers = workers if workers is not None else max(1, min(6, (os.cpu_count() or 2) - 2))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    inp = load()
    for name in ("open_c", "high_c", "low_c", "close_c", "universe", "shortable"):
        assert_sealed(getattr(inp, name))
    feat = features(inp)

    grid, runs = run_grid(inp, feat, configs, workers)
    t_grid = time.time() - t0
    picks_l, book_l = walk_forward(grid, runs, long_only=True)
    picks_ls, book_ls = walk_forward(grid, runs, long_only=False)
    sh = shorts_ship(book_l.equity, book_ls.equity)
    picks, book, label = (picks_ls, book_ls, "long+short") if sh["ship"] else (picks_l, book_l, "long-only")

    randoms = controls(inp, feat, picks, runs, seeds, workers)
    btc = btc_equity(inp)
    result = bar(book.equity, [r.equity for r in randoms], btc)
    # check run: random books that may open every wanted trade, ignoring their own slot cap
    uncapped = None
    if slot_cap_supported():
        un = controls(inp, feat, picks, runs, seeds, workers, slot_cap=False)
        ub = bar(book.equity, [r.equity for r in un], btc)
        uncapped = {y: {"random_median_sharpe": ub["test1"]["detail"][y]["random_median_sharpe"],
                        "pass": ub["test1"]["detail"][y]["pass"],
                        "shortfall_avg": float(np.mean([r.shortfall_by_year[y] for r in un]))} for y in TEST_YEARS}
        uncapped["n_years"] = ub["test1"]["n_years"]
        uncapped["whole_period_random_median_sharpe"] = ub["test1"]["whole_period_random_median_sharpe"]
    frozen = frozen_rules(grid, allow_shorts=sh["ship"])
    frozen_run = runs[(frozen.name, RANK_FUNDING)]

    # trades of the frozen config and of the yearly picks, attributed to single rules
    floors = {c.name: c.risk_floor for c in [frozen, *picks.values()]}
    tr = pd.concat([frozen_run.trades.assign(source="frozen", config=frozen.name, pick_year=np.nan,
                                             entry=frozen.entry),
                    book.trades.assign(source="picks", entry=book.trades["config"].map(
                        {c.name: c.entry for c in picks.values()}))], ignore_index=True)
    tr["rule"] = attribute_rules(inp, feat, tr, floors)
    span = lambda a: ((END - pd.Timestamp(a)).days + 1) / 365
    stats = entry_stats(tr, {"frozen": span(START), "picks": span(f"{TEST_YEARS[0]}-01-01")})

    # funding sensitivity: long+short walk-forward ranked and run at each funding level
    fund_rows = []
    for f in FUNDINGS:
        _, bk = walk_forward(grid, runs, long_only=False, funding=f)
        fm = metrics(runs[(frozen.name, f)].equity)
        fund_rows.append({"funding": f"{f:.0%}", "long+short walk-forward Sharpe": _num(metrics(bk.equity)["sharpe"]),
                          "long+short walk-forward max DD": _pct(metrics(bk.equity)["max_dd"]),
                          "frozen config Sharpe 2014–2025": _num(fm["sharpe"])})

    whole = _ranked(grid, "2014-2025", RANK_FUNDING, long_only=False)
    cols = ["config", "sharpe", "cagr", "max_dd", "trades"]
    fmt = lambda d: d[cols].assign(sharpe=d["sharpe"].map(_num), cagr=d["cagr"].map(_pct),
                                   max_dd=d["max_dd"].map(_pct)).reset_index(drop=True)
    best_by_entry = (whole.groupby("entry", sort=False).head(1)
                     .assign(trades_per_year=lambda d: (d["trades"] / span(START)).map(lambda x: f"{x:.0f}"))
                     [["entry", "config", "sharpe", "cagr", "max_dd", "trades_per_year"]])
    best_by_entry = best_by_entry.assign(sharpe=best_by_entry["sharpe"].map(_num), cagr=best_by_entry["cagr"].map(_pct),
                                         max_dd=best_by_entry["max_dd"].map(_pct))
    # trade stats of each entry type's best config, so every entry type has a win rate and average R
    best_tr = pd.concat([runs[(c, RANK_FUNDING)].trades.assign(source=e, rule=e, config=c)
                         for e, c in zip(best_by_entry["entry"], best_by_entry["config"])], ignore_index=True)
    best_stats = entry_stats(best_tr, {e: span(START) for e in best_by_entry["entry"]})
    best_stats = (best_stats.assign(config=best_stats["source"].map(dict(zip(best_by_entry["entry"], best_by_entry["config"]))),
                                    _o=best_stats["source"].map({e: i for i, e in enumerate(best_by_entry["entry"])}))
                  .sort_values(["_o", "side"]).drop(columns=["_o", "rule"]).rename(columns={"source": "entry"}))
    nan_cfg = grid[(grid["period"] == "2014-2025") & np.isclose(grid["funding"], RANK_FUNDING) & grid["sharpe"].isna()]

    shortfall = {y: {"avg": float(np.mean([r.shortfall_by_year[y] for r in randoms])),
                     "want": randoms[0].wanted_by_year[y]} for y in TEST_YEARS}
    year_rows = []
    for y in TEST_YEARS:
        mb, ml, mbt = (metrics(e.loc[str(y)]) for e in (book.equity, book_l.equity, btc))
        d = result["test1"]["detail"][y]
        year_rows.append({"year": y, "pick": picks[y].name, "book_sharpe": mb["sharpe"], "book_cagr": mb["cagr"],
                          "book_max_dd": mb["max_dd"], "random_median_sharpe": d["random_median_sharpe"],
                          "beats_random": d["pass"], "long_only_pick": picks_l[y].name, "long_only_sharpe": ml["sharpe"],
                          "long_short_pick": picks_ls[y].name, "long_short_sharpe": metrics(book_ls.equity.loc[str(y)])["sharpe"],
                          "btc_sharpe": mbt["sharpe"], "btc_max_dd": mbt["max_dd"],
                          "random_shortfall_avg": shortfall[y]["avg"], "random_wanted": shortfall[y]["want"]})
    year_table = pd.DataFrame(year_rows)
    train_sharpe = {(y, c.name): float(grid[(grid["config"] == c.name) & (grid["period"] == train_period(y))
                                           & np.isclose(grid["funding"], RANK_FUNDING)]["sharpe"].iloc[0])
                    for y in TEST_YEARS for c in (picks_l[y], picks_ls[y])}
    runtime = time.time() - t0

    grid.to_csv(out / "grid.csv", index=False)
    year_table.to_csv(out / "year_table.csv", index=False)
    tr.to_csv(out / "trades.csv", index=False)
    pd.concat([stats, best_stats.rename(columns={"entry": "rule"}).assign(source="best_by_entry")],
              ignore_index=True).to_csv(out / "entry_stats.csv", index=False)
    coins = coin_counts(inp)
    coins.to_csv(out / "coin_counts.csv")
    (out / "picks.json").write_text(json.dumps(_jsonable({
        "shipped": label, "rank_funding": RANK_FUNDING,
        "long_short": {y: c.name for y, c in picks_ls.items()},
        "long_only": {y: c.name for y, c in picks_l.items()}}), indent=2))
    (out / "bar.json").write_text(json.dumps(_jsonable({
        **result, "book": label, "shorts": sh, "seeds": len(list(seeds)),
        "random_shortfall": shortfall, "uncapped_check": uncapped, "runtime_seconds": runtime, "grid_seconds": t_grid,
        "configs_with_no_sharpe": list(nan_cfg["config"])}), indent=2))
    (out / "frozen_rules.json").write_text(json.dumps(_jsonable({
        "config": frozen.name, "regime": frozen.regime, "entry": frozen.entry, "k": frozen.k,
        "risk_floor": frozen.risk_floor, "book": frozen.book, "funding_for_ranking": RANK_FUNDING,
        "metrics_2014_2025": metrics(frozen_run.equity), "shorts_ship": sh["ship"]}), indent=2))

    summary = pd.DataFrame([_summary_row(f"selected ({label})", book.equity),
                            _summary_row("long-only selected", book_l.equity),
                            _summary_row("long+short selected", book_ls.equity),
                            _summary_row("bitcoin buy-and-hold", btc)]).drop_duplicates("book")
    stats_fmt = _fmt_stats(stats)
    write_verdict(out / "verdict.md", {
        "bar": result, "shorts": sh, "picks": picks, "picks_l": picks_l, "picks_ls": picks_ls,
        "shipped_label": label, "shortfall": shortfall, "summary": summary, "train_sharpe": train_sharpe,
        "funding": pd.DataFrame(fund_rows), "top": fmt(whole.head(10)), "bottom": fmt(whole.tail(10)),
        "n_configs": grid["config"].nunique(), "entry_stats": stats_fmt, "best_by_entry": best_by_entry, "coins": coins, "frozen": frozen,
        "best_stats": _fmt_stats(best_stats)[["entry", "config", "side", "trades", "win_rate", "avg_r",
                                              "avg_hold_days", "trades_per_year"]],
        "frozen_metrics": metrics(frozen_run.equity), "runtime": runtime, "uncapped": uncapped})
    print(f"verdict {result['verdict']}; shorts ship {sh['ship']}; frozen {frozen.name}; "
          f"grid {t_grid:.0f} s, total {runtime:.0f} s")
    return {"bar": result, "shorts": sh, "picks": picks, "frozen": frozen, "runtime": runtime, "grid": grid}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--checks", action="store_true", help="robustness checks only (writes checks.md, checks.json)")
    a = ap.parse_args()
    if a.checks:
        from signals.checks import main as run_checks
        run_checks(a.out, workers=a.workers)
    else:
        main(a.out, workers=a.workers)
