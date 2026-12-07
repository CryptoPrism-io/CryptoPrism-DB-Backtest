"""Which week the weekly workflow reports, whether monthly runs, and whether a backup run should skip.

    python -m production.weekly_schedule --today YYYY-MM-DD [--event schedule|workflow_dispatch] [--force-monthly]

Standard library only (the plan job installs nothing). The week matches production.weekly: the last complete
Monday-to-Sunday week before `today`, labelled by the ISO year and week of its Monday. The workflow has
backup crons (Monday 11:00 and Tuesday 05:00 UTC) in case GitHub drops the Monday 05:00 run, so a scheduled
run skips when that week's report already exists.
"""
import argparse
import datetime as dt
import subprocess
from pathlib import Path

REPORT_DIR = Path("reports/signals/live")


def last_monday(today: dt.date) -> dt.date:
    """The most recent Monday on or before today (today itself on a Monday)."""
    return today - dt.timedelta(days=today.weekday())


def week_label(today: dt.date) -> str:
    """YYYY-WW of the last complete Monday-to-Sunday week, as production.weekly.week_label(last_week(today))."""
    monday = last_monday(today) - dt.timedelta(days=7)
    iso = monday.isocalendar()
    return f"{iso.year}-{iso.week:02d}"


def is_monthly(today: dt.date) -> bool:
    """Monthly runs when the most recent Monday is the first Monday of the month (a Monday on day 1..7)."""
    return last_monday(today).day <= 7


def should_skip(event: str, branch_exists: bool, report_on_main: bool) -> bool:
    """Scheduled runs skip when the week's branch or report already exists; manual runs never skip."""
    return event != "workflow_dispatch" and (branch_exists or report_on_main)


def branch_exists(week: str) -> bool:
    out = subprocess.run(["git", "ls-remote", "--heads", "origin", f"weekly/{week}"],
                         check=True, capture_output=True, text=True).stdout
    return bool(out.strip())


def plan(today: dt.date, event: str, force_monthly: bool, branch_exists_fn=branch_exists,
         report_dir: Path = REPORT_DIR) -> dict:
    week = week_label(today)
    report_on_main = (report_dir / f"weekly-{week}.md").exists()
    # only ask the remote when it can change the answer
    on_branch = event != "workflow_dispatch" and not report_on_main and branch_exists_fn(week)
    monthly = is_monthly(today) or (event == "workflow_dispatch" and force_monthly)
    return {
        "today": today.isoformat(),
        "month": today.strftime("%Y-%m"),
        "week": week,
        "monthly": str(monthly).lower(),
        "skip": str(should_skip(event, on_branch, report_on_main)).lower(),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=None, help="YYYY-MM-DD, default today (UTC)")
    ap.add_argument("--event", default="schedule")
    ap.add_argument("--force-monthly", action="store_true")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(dt.timezone.utc).date()
    for k, v in plan(today, a.event, a.force_monthly).items():
        print(f"{k}={v}")


if __name__ == "__main__":
    main()
