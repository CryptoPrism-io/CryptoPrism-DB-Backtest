"""The weekly analysis loop: the live record against the backtest, for the last complete Monday-to-Sunday week.

    python -m production.weekly [--today YYYY-MM-DD] [--out-dir DIR] [--research-note FILE] [--pr-body FILE]

It reads signals_meta, signals_market, signals_watchlist, signals_trades and signals_equity over a
read-only session (db.engine_from_env(read_only=True)), compares the week with the expected band
(production.band, committed as reports/signals/live/expected_band.json) and the research's trade numbers,
and writes reports/signals/live/weekly-YYYY-WW.md. It never writes to the database and never touches the
frozen rules: a change reaches production only through a PR the owner merges.

Drift method:
- weekly return outside the band's 5th..95th percentile of the walk-forward book's weekly returns;
- 4-week drawdown (worst fall along the equity path from 4 Sundays back to this Sunday) below the band's
  5th percentile;
- once at least MIN_TRADES trades have closed: hit rate outside p0 +/- 1.645 * sqrt(p0 (1 - p0) / n), and
  average R outside mu0 +/- 1.645 * sd0 / sqrt(n). p0, mu0 and sd0 are the research's out-of-sample trades
  (normal approximation to the binomial and to the mean; a two-sided 90% interval).
"""
import argparse
import json
import logging
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from production.band import BAND_PATH, DD_WEEKS, window_drawdown

log = logging.getLogger("production.weekly")

REPORT_DIR = Path("reports/signals/live")
START_EQUITY = 100.0
MIN_TRADES = 20
Z90 = 1.6448536269514722
LIVE_TABLES = ("signals_meta", "signals_market", "signals_watchlist", "signals_trades", "signals_equity")
COLUMNS = {
    "market": ["date", "mode", "window_open", "n_breakouts", "rules_version", "stale_held"],
    "watchlist": ["date", "slug", "ref_price"],
    "trades": ["trade_id", "slug", "entry_date", "entry_px", "stop0", "exit_date", "exit_px", "reason", "r_multiple",
               "pnl", "status"],
    "equity": ["date", "equity", "btc_equity", "drawdown", "open_trades"],
}
ORDER = {"market": "date", "watchlist": "date, slug", "trades": "entry_date, trade_id", "equity": "date"}
SELECTS = {name: f"SELECT {', '.join(c)} FROM signals_{name} ORDER BY {ORDER[name]}" for name, c in COLUMNS.items()}
DATES = {"date", "entry_date", "exit_date"}


@dataclass
class Record:
    live_start: pd.Timestamp | None
    market: pd.DataFrame
    watchlist: pd.DataFrame
    trades: pd.DataFrame
    equity: pd.DataFrame


def last_week(today) -> tuple[pd.Timestamp, pd.Timestamp]:
    """(Monday, Sunday) of the last Monday-to-Sunday week that ended before today."""
    today = pd.Timestamp(today).normalize()
    sunday = today - pd.Timedelta(days=today.dayofweek + 1)
    return sunday - pd.Timedelta(days=6), sunday


def week_label(monday) -> str:
    iso = pd.Timestamp(monday).isocalendar()
    return f"{iso.year}-{iso.week:02d}"


def _frame(conn, sql: str) -> pd.DataFrame:
    from sqlalchemy import text

    df = pd.read_sql(text(sql), conn)
    for c in DATES & set(df.columns):
        df[c] = pd.to_datetime(df[c])
    return df


def read_record(engine) -> Record:
    """The live record. Tables that do not exist yet read as empty."""
    from sqlalchemy import text  # in production/requirements.txt, not in the research venv

    with engine.connect() as c:
        have = {t: c.execute(text(f"SELECT to_regclass('{t}') IS NOT NULL")).scalar() for t in LIVE_TABLES}
        live = None
        if have["signals_meta"]:
            v = c.execute(text("SELECT value FROM signals_meta WHERE key = 'live_start'")).scalar()
            live = pd.Timestamp(v) if v else None
        frames = {}
        for name, sql in SELECTS.items():
            if have[f"signals_{name}"]:
                frames[name] = _frame(c, sql)
            else:
                frames[name] = pd.DataFrame(columns=COLUMNS[name])
    return Record(live, **frames)


def load_band(path: Path = BAND_PATH) -> dict:
    return json.loads(Path(path).read_text())


# the numbers -----------------------------------------------------------------------------------

def slippage(trades: pd.DataFrame, watchlist: pd.DataFrame) -> pd.DataFrame:
    """Each trade's fill against the signal: entry_px over the ref_price (the D close) of its watchlist row
    on the day before entry_date, minus 1. A trade without that row gets NaN."""
    t = trades[["trade_id", "slug", "entry_date", "entry_px"]].copy()
    t["signal_date"] = pd.to_datetime(t["entry_date"]) - pd.Timedelta(days=1)
    w = watchlist[["date", "slug", "ref_price"]].rename(columns={"date": "signal_date"})
    # empty frames come back with any dtype; the keys must agree for the merge
    t = t.assign(slug=t["slug"].astype(object))
    w = w.assign(signal_date=pd.to_datetime(w["signal_date"]), slug=w["slug"].astype(object))
    out = t.merge(w, on=["signal_date", "slug"], how="left")
    out["slippage"] = out["entry_px"].astype(float) / out["ref_price"].astype(float) - 1.0
    return out


def _at_or_before(eq: pd.Series, day):
    s = eq.loc[:day]
    return (s.index[-1], float(s.iloc[-1])) if len(s) else (None, None)


def drift_flags(s: dict, band: dict) -> list[str]:
    """Why the week is outside what the backtest expects (empty: no drift)."""
    out = []
    wr, dd = band["weekly_return"], band["drawdown_4w"]
    if s["week_return"] is not None and not wr["p5"] <= s["week_return"] <= wr["p95"]:
        out.append(f"weekly return {_pct(s['week_return'])} is outside the band {_pct(wr['p5'])} to {_pct(wr['p95'])}")
    if s["drawdown_4w"] is not None and s["drawdown_4w"] < dd["p5"]:
        out.append(f"4-week drawdown {_pct(s['drawdown_4w'])} is below the band's 5th percentile {_pct(dd['p5'])}")
    n = s["closed_to_date"]
    if n >= MIN_TRADES:
        lo, hi = hit_interval(band, n)
        if not lo <= s["hit_rate"] <= hi:
            out.append(f"hit rate {_pct(s['hit_rate'])} after {n} trades is outside the 90% interval "
                       f"{_pct(lo)} to {_pct(hi)}")
        lo, hi = r_interval(band, n)
        if not lo <= s["avg_r"] <= hi:
            out.append(f"average R {s['avg_r']:.2f} after {n} trades is outside the 90% interval {lo:.2f} to {hi:.2f}")
    return out


def hit_interval(band: dict, n: int) -> tuple[float, float]:
    p0 = band["research_trades"]["win_rate"]
    h = Z90 * math.sqrt(p0 * (1 - p0) / n)
    return p0 - h, p0 + h


def r_interval(band: dict, n: int) -> tuple[float, float]:
    rt = band["research_trades"]
    h = Z90 * rt["sd_r"] / math.sqrt(n)
    return rt["avg_r"] - h, rt["avg_r"] + h


def week_stats(rec: Record, monday, sunday, band: dict) -> dict:
    monday, sunday = pd.Timestamp(monday), pd.Timestamp(sunday)
    s = {"monday": monday, "sunday": sunday, "live_start": rec.live_start, "week_return": None, "btc_return": None,
         "drawdown_4w": None, "drawdown": None, "max_drawdown": None, "partial": False, "last_date": None,
         "closed_to_date": 0, "hit_rate": None, "avg_r": None}
    live = rec.live_start is not None and rec.live_start <= sunday and len(rec.equity)
    s["live"] = bool(live)
    tr = rec.trades
    s["opened"] = tr[(tr["entry_date"] >= monday) & (tr["entry_date"] <= sunday)]
    s["closed"] = tr[(tr["status"] == "closed") & (tr["exit_date"] >= monday) & (tr["exit_date"] <= sunday)]
    done = tr[(tr["status"] == "closed") & (tr["exit_date"] <= sunday)]
    s["closed_to_date"] = len(done)
    s["open_now"] = int(((tr["entry_date"] <= sunday) & ((tr["status"] == "open") | (tr["exit_date"] > sunday))).sum())
    if len(done):
        s["hit_rate"] = float((done["pnl"] > 0).mean())
        s["avg_r"] = float(done["r_multiple"].astype(float).mean())
    slip = slippage(tr[tr["entry_date"] <= sunday], rec.watchlist)
    s["slip_week"] = slip[(slip["entry_date"] >= monday)]
    s["slip_avg"] = float(slip["slippage"].mean()) if slip["slippage"].notna().any() else None
    m = rec.market[(rec.market["date"] >= monday) & (rec.market["date"] <= sunday)]
    s["market_days"] = len(m)
    s["window_days"] = int(m["window_open"].astype(bool).sum())
    s["bull_days"] = int((m["mode"] == "bull").sum())
    stale = m[m["stale_held"].fillna("") != ""]
    s["stale_days"] = len(stale)
    s["stale_coins"] = sorted({c for v in stale["stale_held"] for c in v.split(",") if c})
    s["mode"] = m["mode"].iloc[-1] if len(m) else None
    s["rules_version"] = rec.market["rules_version"].iloc[-1] if len(rec.market) else None
    if live:
        eq = rec.equity.set_index("date")
        end_day, end_eq = _at_or_before(eq["equity"], sunday)
        s["last_date"] = end_day
        if end_day is not None and end_day >= monday:
            base_day, base_eq = _at_or_before(eq["equity"], monday - pd.Timedelta(days=1))
            s["partial"] = base_day is None  # the record started inside this week: measured from 100
            base_eq = START_EQUITY if base_day is None else base_eq
            s["week_return"] = end_eq / base_eq - 1.0
            btc = eq["btc_equity"].astype(float)
            _, btc_end = _at_or_before(btc, sunday)
            _, btc_base = _at_or_before(btc, monday - pd.Timedelta(days=1))
            s["btc_return"] = btc_end / (START_EQUITY if btc_base is None else btc_base) - 1.0
            start = sunday - pd.Timedelta(days=7 * DD_WEEKS)
            path = eq["equity"].loc[start:sunday].astype(float).tolist()
            if rec.live_start > start:  # the book's 100 before its first day
                path = [START_EQUITY] + path
            s["drawdown_4w"] = window_drawdown(path)
            s["drawdown"] = float(eq["drawdown"].loc[:sunday].iloc[-1])
            s["max_drawdown"] = float(eq["drawdown"].loc[:sunday].min())
    s["drift"] = drift_flags(s, band)
    return s


# rendering -------------------------------------------------------------------------------------

def _pct(x, sign=True) -> str:
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "n/a"
    return f"{100 * x:+.2f}%" if sign else f"{100 * x:.1f}%"


def _day(d) -> str:
    return "n/a" if d is None or pd.isna(d) else pd.Timestamp(d).date().isoformat()


def _trade_table(df: pd.DataFrame, closed: bool) -> list[str]:
    if closed:
        lines = ["| Trade | Entry | Exit | Exit price | Reason | R | P&L |", "|---|---|---|---|---|---|---|"]
        for r in df.itertuples():
            lines.append(f"| {r.trade_id} | {_day(r.entry_date)} | {_day(r.exit_date)} | {r.exit_px:.6g} | {r.reason} "
                         f"| {r.r_multiple:.2f} | {r.pnl:.2f} |")
    else:
        lines = ["| Trade | Entry | Fill | Stop | Status |", "|---|---|---|---|---|"]
        for r in df.itertuples():
            lines.append(f"| {r.trade_id} | {_day(r.entry_date)} | {r.entry_px:.6g} | {r.stop0:.6g} | {r.status} |")
    return lines


def render(s: dict, band: dict, label: str, research_note: str | None = None) -> str:
    wr, dd, rt = band["weekly_return"], band["drawdown_4w"], band["research_trades"]
    L = [f"# Weekly signals report {label}", "",
         f"Week: Monday {_day(s['monday'])} to Sunday {_day(s['sunday'])} (UTC). "
         f"Live since {_day(s['live_start'])}. Rules: `{s['rules_version'] or 'n/a'}`.", ""]
    L += [f"**Drift flag: {'YES' if s['drift'] else 'none'}**", ""]
    L += [f"- {d}" for d in s["drift"]] + ([""] if s["drift"] else [])
    if not s["live"]:
        L += ["The live record has no rows for this week yet, so there is nothing to compare.", ""]
    else:
        if s["partial"]:
            L += [f"The record started on {_day(s['live_start'])}, inside this week, so the week is measured from the "
                  f"book's starting 100.", ""]
        if s["last_date"] is not None and s["last_date"] < s["sunday"]:
            L += [f"The latest record date is {_day(s['last_date'])}, before Sunday: the week is measured to that date.", ""]
    L += ["## Model book vs expected", "",
          "| | This week | Expected (backtest, 2018–2025) |", "|---|---|---|",
          f"| Model book return | {_pct(s['week_return'])} | {_pct(wr['p5'])} to {_pct(wr['p95'])} (5th–95th pct) |",
          f"| BTC return | {_pct(s['btc_return'])} | |",
          f"| 4-week drawdown | {_pct(s['drawdown_4w'])} | above {_pct(dd['p5'])} (5th pct; median {_pct(dd['p50'])}) |",
          f"| Drawdown now (from the record's peak) | {_pct(s['drawdown'])} | |",
          f"| Worst drawdown since launch | {_pct(s['max_drawdown'])} | |", ""]
    L += ["## Trades", ""]
    if not len(s["opened"]) and not len(s["closed"]) and not s["closed_to_date"] and not s["open_now"]:
        L += ["No trades yet. The model book has not opened a trade since launch.", ""]
    else:
        L += [f"Opened this week: {len(s['opened'])}. Closed this week: {len(s['closed'])}. "
              f"Open at the end of the week: {s['open_now']}.", ""]
        if len(s["opened"]):
            L += ["### Opened", ""] + _trade_table(s["opened"], closed=False) + [""]
        if len(s["closed"]):
            L += ["### Closed", ""] + _trade_table(s["closed"], closed=True) + [""]
    n = s["closed_to_date"]
    L += ["## Hit rate and average R to date", "",
          f"Research, out of sample: hit rate {_pct(rt['win_rate'], False)}, average R {rt['avg_r']:.2f} "
          f"({rt['n']} trades).", ""]
    if n == 0:
        L += ["No closed trades yet.", ""]
    else:
        L += [f"Live: {n} closed trades, hit rate {_pct(s['hit_rate'], False)}, average R {s['avg_r']:.2f}.", ""]
        if n >= MIN_TRADES:
            hl, hh = hit_interval(band, n)
            rl, rh = r_interval(band, n)
            L += [f"90% interval at n = {n}: hit rate {_pct(hl, False)} to {_pct(hh, False)}, "
                  f"average R {rl:.2f} to {rh:.2f}.", ""]
    if n < MIN_TRADES:
        L += [f"The drift test on hit rate and average R starts at {MIN_TRADES} closed trades ({n} so far).", ""]
    L += ["## Slippage", "",
          "Fill (entry_px, the next open) against the signal's reference price (the D close in signals_watchlist). "
          "The 0.2% fee per side is charged on top and is not in these numbers.", ""]
    sw = s["slip_week"]
    if not len(sw):
        L += ["No entries this week." if s["slip_avg"] is not None else "No entries yet.", ""]
    else:
        L += ["| Trade | Signal close | Fill | Slippage |", "|---|---|---|---|"]
        for r in sw.itertuples():
            ref = "missing" if pd.isna(r.ref_price) else f"{r.ref_price:.6g}"
            L.append(f"| {r.trade_id} | {ref} | {r.entry_px:.6g} | {_pct(r.slippage)} |")
        L += [""]
    if s["slip_avg"] is not None:
        L += [f"Average slippage since launch: {_pct(s['slip_avg'])}.", ""]
    L += ["## Market days", "",
          f"- Days recorded this week: {s['market_days']}; bull days: {s['bull_days']}; "
          f"mode at the end of the week: {s['mode'] or 'n/a'}.",
          f"- Entry window open: {s['window_days']} of {s['market_days']} days.",
          f"- Days with a held coin missing its row (stale_held): {s['stale_days']}"
          + (f" ({', '.join(s['stale_coins'])})." if s["stale_coins"] else "."), ""]
    if research_note:
        L += ["## Monthly re-research", "", research_note.strip(), ""]
    L += ["## Method", "",
          f"The band is the research's walk-forward long-only book, 2018–2025 ({wr['n_weeks']} weeks; "
          f"{_pct(wr['share_zero'], False)} of them flat in cash). Drift is flagged when the week's return is outside its "
          f"5th–95th percentile, when the 4-week drawdown is below its 5th percentile, or, after {MIN_TRADES} closed "
          "trades, when the hit rate or average R is outside the 90% interval around the research numbers "
          "(normal approximation: p0 ± 1.645·√(p0(1−p0)/n), mu0 ± 1.645·sd0/√n). By chance alone the return test "
          "flags about 1 week in 10 and the drawdown test up to 1 in 20, so expect a flag roughly every 6–8 weeks "
          "with nothing wrong; the hit-rate and R tests are re-run every week, so a single flag is weak evidence. See "
          "`reports/signals/live/expected_band.json` for how the band was built.", "",
          "This report changes nothing. The frozen rules change only through a PR the owner merges."]
    return "\n".join(L) + "\n"


def pr_body(s: dict, label: str, path: Path) -> str:
    flag = "YES: " + "; ".join(s["drift"]) if s["drift"] else "none"
    trades = (f"{len(s['opened'])} opened, {len(s['closed'])} closed this week; {s['closed_to_date']} closed to date"
              if s["closed_to_date"] or s["open_now"] or len(s["opened"]) else "no trades yet")
    return "\n".join([
        f"Weekly signals report {label} (week {_day(s['monday'])} to {_day(s['sunday'])}).", "",
        f"- **Drift flag:** {flag}",
        f"- Model book {_pct(s['week_return'])}, BTC {_pct(s['btc_return'])}, 4-week drawdown {_pct(s['drawdown_4w'])}",
        f"- Trades: {trades}",
        f"- Entry window open {s['window_days']} of {s['market_days']} days; stale_held days {s['stale_days']}", "",
        f"Report: `{path}`. Merging this PR only adds the report; it changes no rule.", ""])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m production.weekly")
    p.add_argument("--today", help="YYYY-MM-DD (UTC); default: today. The report covers the week before it.")
    p.add_argument("--out-dir", type=Path, default=REPORT_DIR)
    p.add_argument("--band", type=Path, default=BAND_PATH)
    p.add_argument("--research-note", type=Path, help="a file whose text goes into the report's re-research section")
    p.add_argument("--pr-body", type=Path, help="write the PR body here")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    from production import db

    today = pd.Timestamp(args.today) if args.today else pd.Timestamp(db.utc_today())
    monday, sunday = last_week(today)
    label = week_label(monday)
    band = load_band(args.band)
    engine = db.engine_from_env(read_only=True)
    rec = read_record(engine)
    s = week_stats(rec, monday, sunday, band)
    note = args.research_note.read_text() if args.research_note and args.research_note.exists() else None
    args.out_dir.mkdir(parents=True, exist_ok=True)
    path = args.out_dir / f"weekly-{label}.md"
    path.write_text(render(s, band, label, note))
    if args.pr_body:
        args.pr_body.write_text(pr_body(s, label, path))
    print(f"wrote {path}; drift: {'yes' if s['drift'] else 'no'}", flush=True)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as fh:
            fh.write(f"week={label}\nreport={path}\ndrift={'yes' if s['drift'] else 'no'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
