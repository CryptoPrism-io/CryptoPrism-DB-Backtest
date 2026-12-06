"""Monthly re-research: the signals research re-run on a rolled window, read-only.

    python -m production.reresearch [--today YYYY-MM-DD] [--out DIR] [--seeds N] [--workers N]

Rolling seal: the latest 12 complete months before today are the forward sample and are never read (the
OHLCV query stops at the seal). The research window is 2014-01-01..seal, where seal is the last day of the
month 12 months before the last complete month; run in December 2026 it is 2025-11-30, the original seal.

Steps, all reused from the tested code: OHLCV from the database up to the seal; grades by the production path
(production.daily.prism_ranks + portfolio.data.daily_grades, equal to the research grades: Task 1);
signals.data.inputs_from_ohlcv; then signals.research's run_grid, walk_forward, controls, btc_equity, bar and
frozen_rules on a research.Window that ends at the seal.

Scope: the grid's long-only configs (90 of 180). Shorts did not ship and production.daily refuses a
long+short book, so a long+short config could never be proposed. The full long-only grid fits the Actions
time limit, so it is not capped.

Proposal rule: the rolled walk-forward book passes all three tests of the bar AND the config that the
research's freezing rule picks on the rolled window (best with-cost Sharpe over the whole window) is not the
current frozen config. The output is evidence files in --out (never the frozen rules file) and summary.json,
which the workflow reads to decide whether to open a "Monthly re-research" PR.
"""
import argparse
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.data import daily_grades
from portfolio.metrics import metrics
from production.daily import first_seen, load_rules, prism_ranks
from signals import research
from signals.data import inputs_from_ohlcv
from signals.features import features
from signals.sim import Config

log = logging.getLogger("production.reresearch")

FORWARD_MONTHS = 12
FIRST_TEST_YEAR = 2018
MIN_MONTHS_IN_TEST_YEAR = 6
OHLCV_FROM = pd.Timestamp("2010-01-01")
OUT_ROOT = Path("reports/signals/live")


def is_first_monday(day) -> bool:
    day = pd.Timestamp(day)
    return day.dayofweek == 0 and day.day <= 7


def rolling_seal(today) -> dict:
    """seal (the research window's last day) and the forward sample it keeps out: the 12 complete
    months before today's month."""
    today = pd.Timestamp(today).normalize()
    forward_end = today.replace(day=1) - pd.Timedelta(days=1)
    forward_start = (forward_end.replace(day=1) - pd.DateOffset(months=FORWARD_MONTHS - 1)).normalize()
    return {"seal": forward_start - pd.Timedelta(days=1), "forward_start": forward_start, "forward_end": forward_end}


def window_for(seal) -> research.Window:
    """Test years 2018..the seal's year; a last year with under 6 months is left out of the test years
    (it is still in the grid and the whole-window ranking)."""
    seal = pd.Timestamp(seal)
    last = seal.year if seal.month >= MIN_MONTHS_IN_TEST_YEAR else seal.year - 1
    return research.Window(research.START, seal, tuple(range(FIRST_TEST_YEAR, last + 1)))


def tested_end(w: research.Window) -> pd.Timestamp:
    """The last day the walk-forward book covers: 31 Dec of the last test year, or the seal if earlier.
    BTC is measured over the same days, so a dropped partial year is in neither."""
    return min(w.end, pd.Timestamp(f"{w.test_years[-1]}-12-31"))


def long_configs() -> list[Config]:
    return [c for c in research.all_configs() if c.book == "long"]


def build_inputs(ohlcv: pd.DataFrame, seal):
    """Inputs and features from long OHLCV, by the production grade path, sealed at seal."""
    seal = pd.Timestamp(seal)
    ohlcv = ohlcv[ohlcv["date"] <= seal]
    grades = daily_grades(prism_ranks(ohlcv, first_seen(ohlcv)))
    inp = inputs_from_ohlcv(ohlcv, grades, until=seal)
    for name in ("close", "close_c", "universe"):
        last = getattr(inp, name).index.max()
        if last > seal:
            raise AssertionError(f"{name} reaches {last.date()}, past the seal {seal.date()}")
    return inp, features(inp)


def rerun(inp, feat, w: research.Window, frozen: Config, configs=None, seeds=research.SEEDS,
          workers: int = 1) -> tuple[dict, pd.DataFrame]:
    """(summary, grid) of the research on window w. Pure: reads nothing and writes nothing."""
    t0 = time.time()
    configs = long_configs() if configs is None else configs
    share = workers > 1
    grid, runs = research.run_grid(inp, feat, configs, workers, w, share=share)
    picks, book = research.walk_forward(grid, runs, long_only=True, w=w)
    randoms = research.controls(inp, feat, picks, runs, seeds, workers, w=w, share=share)
    btc = research.btc_equity(inp, w.test_years[0], tested_end(w))
    result = research.bar(book.equity, [r.equity for r in randoms], btc, years=list(w.test_years))
    candidate = research.frozen_rules(grid, allow_shorts=False, w=w)

    def whole(name):
        row = grid[(grid["config"] == name) & (grid["period"] == w.whole)
                   & np.isclose(grid["funding"], research.RANK_FUNDING)]
        return None if row.empty else {k: float(row[k].iloc[0]) for k in ("sharpe", "cagr", "max_dd", "trades")}

    summary = {
        "window": {"start": w.start.date().isoformat(), "end": w.end.date().isoformat(),
                   "test_years": list(w.test_years)},
        "n_configs": len(configs), "seeds": len(list(seeds)),
        "picks": {y: c.name for y, c in picks.items()},
        "bar": result, "book": metrics(book.equity), "btc": metrics(btc),
        "frozen": frozen.name, "frozen_whole": whole(frozen.name),
        "candidate": candidate.name, "candidate_whole": whole(candidate.name),
        "propose": bool(result["verdict"] == "yes" and candidate.name != frozen.name),
        "runtime_seconds": time.time() - t0,
    }
    return summary, grid


def _f(x, pct=False) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{100 * x:.1f}%" if pct else f"{x:.2f}"


def evidence_md(s: dict, label: str) -> str:
    b = s["bar"]
    L = [f"# Monthly re-research {label}", "",
         f"Window {s['window']['start']}..{s['window']['end']} (rolling seal: the 12 months after it stay sealed). "
         f"Test years {s['window']['test_years'][0]}–{s['window']['test_years'][-1]}. "
         f"{s['n_configs']} long-only configs, {s['seeds']} random seeds.", "",
         f"**Bar verdict on the rolled window: {b['verdict']}.** "
         f"Test 1: {b['test1']['n_years']} of {len(s['window']['test_years'])} years (needs {b['test1']['need']}). "
         f"Test 2: book Sharpe {_f(b['test2']['book_sharpe'])} vs BTC {_f(b['test2']['btc_sharpe'])}. "
         f"Test 3: book max drawdown {_f(b['test3']['book_max_dd'], True)} vs BTC {_f(b['test3']['btc_max_dd'], True)}.", "",
         f"Frozen config `{s['frozen']}`; the freezing rule on the rolled window picks `{s['candidate']}`.", "",
         "| Config | Sharpe | CAGR | Max DD | Trades |", "|---|---|---|---|---|"]
    for key in ("frozen", "candidate"):
        m = s[f"{key}_whole"] or {}
        L.append(f"| {s[key]} | {_f(m.get('sharpe'))} | {_f(m.get('cagr'), True)} | {_f(m.get('max_dd'), True)} "
                 f"| {int(m['trades']) if m else 'n/a'} |")
    L += ["", "| Year | Pick | Book Sharpe | Random median | Pass |", "|---|---|---|---|---|"]
    for y in s["window"]["test_years"]:
        d = b["test1"]["detail"][y]
        L.append(f"| {y} | {s['picks'][y]} | {_f(d['book_sharpe'])} | {_f(d['random_median_sharpe'])} "
                 f"| {'yes' if d['pass'] else 'no'} |")
    L += ["", ("**Proposal:** the rolled book passes the bar and the freezing rule picks a different config. "
               "Merging this PR adds the evidence only; changing the frozen rules is the owner's separate decision."
               if s["propose"] else "No proposal: the frozen rules stay."), ""]
    return "\n".join(L)


def note(s: dict) -> str:
    """The short note for the week's report when nothing is proposed."""
    b = s["bar"]
    return (f"Re-research on {s['window']['start']}..{s['window']['end']} ({s['n_configs']} long-only configs): "
            f"bar verdict {b['verdict']} (test 1 {b['test1']['n_years']} of {len(s['window']['test_years'])} years); "
            f"the freezing rule picks `{s['candidate']}`, frozen is `{s['frozen']}`. "
            + ("A proposal PR was opened." if s["propose"] else "No change proposed."))


def write_evidence(out: Path, s: dict, grid: pd.DataFrame, label: str) -> list[Path]:
    """Evidence files, all inside out. Refuses the research folder, where the frozen rules live."""
    out = Path(out)
    if out.resolve() == research.OUT_DIR.resolve() or research.OUT_DIR.resolve() in out.resolve().parents:
        raise ValueError(f"{out} is the research folder: the loop never writes there")
    out.mkdir(parents=True, exist_ok=True)
    files = {"summary.json": json.dumps(research._jsonable(s), indent=2) + "\n",
             "evidence.md": evidence_md(s, label), "note.md": note(s) + "\n"}
    paths = []
    for name, body in files.items():
        (out / name).write_text(body)
        paths.append(out / name)
    grid.to_csv(out / "grid.csv", index=False)
    paths.append(out / "grid.csv")
    return paths


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m production.reresearch")
    p.add_argument("--today", help="YYYY-MM-DD (UTC); default: today")
    p.add_argument("--out", type=Path, help=f"default: {OUT_ROOT}/research-YYYY-MM")
    p.add_argument("--seeds", type=int, default=len(research.SEEDS))
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from production import db

    today = pd.Timestamp(args.today) if args.today else pd.Timestamp(db.utc_today())
    label = today.strftime("%Y-%m")
    seal = rolling_seal(today)
    w = window_for(seal["seal"])
    log.info("seal %s, forward sample %s..%s kept out, test years %s", seal["seal"].date(),
             seal["forward_start"].date(), seal["forward_end"].date(), list(w.test_years))
    engine = db.engine_from_env(read_only=True)
    ohlcv = db.read_ohlcv(engine, OHLCV_FROM, seal["seal"])
    log.info("read %d OHLCV rows up to %s", len(ohlcv), ohlcv["date"].max().date())
    inp, feat = build_inputs(ohlcv, seal["seal"])
    del ohlcv
    s, grid = rerun(inp, feat, w, load_rules(), seeds=range(args.seeds), workers=args.workers)
    s["forward_sample"] = {"start": seal["forward_start"].date().isoformat(),
                           "end": seal["forward_end"].date().isoformat()}
    out = args.out or OUT_ROOT / f"research-{label}"
    write_evidence(out, s, grid, label)
    print(f"verdict {s['bar']['verdict']}; candidate {s['candidate']}; propose {s['propose']}; "
          f"{s['runtime_seconds']:.0f} s; wrote {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
