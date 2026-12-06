"""The daily job: read dbcp, compute the five tables, write them in one transaction.

    python -m production.run [--as-of YYYY-MM-DD] [--live-start YYYY-MM-DD] [--dry-run]

as_of defaults to the latest complete OHLCV date (pick_as_of, Ruling S4); an explicit --as-of must itself be
complete. live_start comes from --live-start, else
LIVE_START_FILE; with neither, this is the first run: live_start = as_of, and the file is written (not on
a dry run) for the workflow to hand on. --dry-run computes and prints, and writes nothing.
"""
import argparse
import logging
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd

from production import db
from production.daily import (HISTORY_DAYS, MAX_LAG_DAYS, StaleData, check_fresh, compute, load_rules,
                              pick_as_of)

LIVE_START_FILE = Path("reports/signals/live/LIVE_START")
log = logging.getLogger("production.run")


def git_sha() -> str:
    if os.getenv("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"][:7]
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def known_live_start(flag, path: Path | None = None):
    """The flag, else the file, else None (the first run)."""
    if flag:
        return pd.Timestamp(flag)
    path = path or LIVE_START_FILE
    if path.exists():
        return pd.Timestamp(path.read_text().strip())
    return None


def summary(outputs, as_of, live_start, first_run, dry_run) -> str:
    with pd.option_context("display.width", 200, "display.max_columns", 20, "display.max_rows", 200):
        lines = [
            f"as_of={as_of.date()} live_start={live_start.date()} first_run={first_run} dry_run={dry_run}",
            "rows: " + ", ".join(f"{name}={len(getattr(outputs, name))}"
                                 for name in ("prism_scores", "market", "watchlist", "trades", "equity")),
            "graded coins: " + str(int((outputs.prism_scores["status"] == "graded").sum())),
            "market:", outputs.market.to_string(index=False),
            "watchlist:",
            outputs.watchlist.drop(columns=["trail_rule", "label"]).to_string(index=False)
            if len(outputs.watchlist) else "(empty: window closed)",
            "equity (last 5):", outputs.equity.tail(5).to_string(index=False),
        ]
    return "\n".join(lines)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m production.run")
    p.add_argument("--as-of", help="YYYY-MM-DD; default: the latest complete OHLCV date")
    p.add_argument("--live-start", help=f"YYYY-MM-DD; default: {LIVE_START_FILE}, else as_of (first run)")
    p.add_argument("--dry-run", action="store_true", help="compute and print, write nothing")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    rules = load_rules()
    engine = db.engine_from_env()
    try:
        today = pd.Timestamp(args.as_of) if args.as_of else pd.Timestamp(db.utc_today())
        live_start = known_live_start(args.live_start)
        first_run = live_start is None
        # on the first run live_start = as_of, which is at most MAX_LAG_DAYS before today
        anchor = today - pd.Timedelta(days=MAX_LAG_DAYS) if first_run else live_start
        start = anchor - pd.Timedelta(days=HISTORY_DAYS)
        log.info("today=%s live_start=%s rules=%s, reading OHLCV from %s", today.date(),
                 "first run" if first_run else live_start.date(), rules.name, start.date())
        seen = db.read_first_seen(engine)
        ohlcv = db.read_ohlcv(engine, start, today)
        as_of = pick_as_of(ohlcv, today.date(), seen)
        if args.as_of and as_of != today:
            raise StaleData(f"--as-of {today.date()} is not a complete OHLCV date")
        if first_run:
            live_start = as_of
        check_fresh(ohlcv[ohlcv["date"] <= as_of], (as_of + pd.Timedelta(days=1)).date())
        outputs = compute(ohlcv, as_of.date(), live_start.date(), rules, first_seen=seen, sha=git_sha())
    except StaleData as e:
        log.error("stale data, nothing written: %s", e)
        return 1

    print(summary(outputs, as_of, live_start, first_run, args.dry_run), flush=True)
    if args.dry_run:
        log.info("dry run: nothing written")
        return 0
    db.apply_schema(engine)
    counts = db.upsert(engine, outputs, live_start)
    print("written: " + ", ".join(f"{t}={n}" for t, n in counts.items()), flush=True)
    if first_run:
        LIVE_START_FILE.parent.mkdir(parents=True, exist_ok=True)
        LIVE_START_FILE.write_text(f"{live_start.date()}\n")
        print(f"first run: wrote {LIVE_START_FILE} = {live_start.date()} (commit it)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
