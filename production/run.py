"""The daily job: read dbcp, compute the tables, write them in one transaction.

    python -m production.run [--as-of YYYY-MM-DD] [--live-start YYYY-MM-DD] [--dry-run]

as_of defaults to the latest complete OHLCV date (pick_as_of, Ruling S4); an explicit --as-of must itself be
complete. live_start is stored in dbcp's signals_meta by the first run (Ruling S6); --live-start sets it on
the first run only (default: as_of) and must match the stored value afterwards. A run whose as_of is before
the last written date is refused. --dry-run computes and prints, and writes nothing.
"""
import argparse
import logging
import os
import subprocess
import sys

import pandas as pd

from production import db
from production.daily import (HISTORY_DAYS, MAX_LAG_DAYS, StaleData, check_fresh, compute, load_rules,
                              pick_as_of)
from production.state import StateError, resolve_live_start

log = logging.getLogger("production.run")


def git_sha() -> str:
    if os.getenv("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"][:7]
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _rows(df) -> str:
    return "FAILED" if df is None else str(len(df))


def summary(outputs, as_of, live_start, first_run, dry_run) -> str:
    with pd.option_context("display.width", 200, "display.max_columns", 20, "display.max_rows", 200):
        lines = [
            f"as_of={as_of.date()} live_start={live_start.date()} first_run={first_run} dry_run={dry_run}",
            "rows: " + ", ".join(f"{name}={_rows(getattr(outputs, name))}"
                                 for name in ("prism_scores", "market", "watchlist", "trades", "equity",
                                              "prism_market", "dmv_reads")),
            "graded coins: " + str(int((outputs.prism_scores["status"] == "graded").sum())),
            "market:", outputs.market.to_string(index=False),
            "prism market:", _rows(None) if outputs.prism_market is None
            else outputs.prism_market.to_string(index=False),
            "watchlist:",
            outputs.watchlist.drop(columns=["trail_rule", "label"]).to_string(index=False)
            if len(outputs.watchlist) else "(empty: window closed)",
            "equity (last 5):", outputs.equity.tail(5).to_string(index=False),
        ]
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m production.run")
    p.add_argument("--as-of", help="YYYY-MM-DD; default: the latest complete OHLCV date")
    p.add_argument("--live-start", help="YYYY-MM-DD, first run only; default: as_of")
    p.add_argument("--dry-run", action="store_true", help="compute and print, write nothing")
    p.add_argument("--skip-if-done", action="store_true",
                   help="stop at once when the newest OHLCV day is already written (the scheduled runs)")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    rules = load_rules()
    engine = db.engine_from_env()
    try:
        today = pd.Timestamp(args.as_of) if args.as_of else pd.Timestamp(db.utc_today())
        state = db.read_record_state(engine)
        # An old last day goes on to the normal path, which fails the run: prices have stopped.
        fresh = state.last_date is not None and today - state.last_date <= pd.Timedelta(days=MAX_LAG_DAYS)
        if args.skip_if_done and not args.as_of and fresh and db.day_is_done(engine, state.last_date):
            print(f"nothing to do: {state.last_date.date()} is the newest OHLCV day and is already written")
            return 0
        stored = state.live_start
        flag = pd.Timestamp(args.live_start) if args.live_start else None
        # with nothing stored, live_start is the flag or as_of, which is at most MAX_LAG_DAYS before today
        anchor = next(d for d in (stored, flag, today - pd.Timedelta(days=MAX_LAG_DAYS)) if d is not None)
        start = anchor - pd.Timedelta(days=HISTORY_DAYS)
        log.info("today=%s stored live_start=%s last written=%s rules=%s, reading OHLCV from %s", today.date(),
                 stored.date() if stored is not None else None,
                 state.last_date.date() if state.last_date is not None else None, rules.name, start.date())
        seen = db.read_first_seen(engine)
        ohlcv = db.read_ohlcv(engine, start, today)
        as_of = pick_as_of(ohlcv, today.date(), seen)
        if args.as_of and as_of != today:
            raise StaleData(f"--as-of {today.date()} is not a complete OHLCV date")
        live_start, first_run = resolve_live_start(state, flag, as_of)
        check_fresh(ohlcv[ohlcv["date"] <= as_of], (as_of + pd.Timedelta(days=1)).date())
        outputs = compute(ohlcv, as_of.date(), live_start.date(), rules, first_seen=seen, sha=git_sha())
    except StaleData as e:
        log.error("stale data, nothing written: %s", e)
        return 1
    except StateError as e:
        log.error("refused, nothing written: %s", e)
        return 1

    print(summary(outputs, as_of, live_start, first_run, args.dry_run), flush=True)
    if args.dry_run:
        log.info("dry run: nothing written")
        return _extras_status(outputs)
    db.apply_schema(engine)
    try:
        counts = db.upsert(engine, outputs, live_start)
    except StateError as e:  # the state moved between the read and the write
        log.error("refused, nothing written: %s", e)
        return 1
    print("written: " + ", ".join(f"{t}={n}" for t, n in counts.items()), flush=True)
    if first_run:
        print(f"first run: stored live_start = {live_start.date()} in signals_meta", flush=True)
    return _extras_status(outputs)


def _extras_status(outputs) -> int:
    """1 when an extra failed (the signals were still written), so the Actions run shows red."""
    failed = outputs.failed_extras
    if failed:
        print(f"::error::extras failed and were not written: {', '.join(failed)} (see the traceback above)",
              flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
