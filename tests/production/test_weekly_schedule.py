import datetime as dt

import pandas as pd
import pytest

from production import weekly, weekly_schedule as ws

D = dt.date


def no_branch(_week):
    raise AssertionError("remote should not be asked")


@pytest.mark.parametrize("day", [D(2026, 12, 7) + dt.timedelta(days=i) for i in range(-400, 400, 3)])
def test_week_label_matches_weekly(day):
    assert ws.week_label(day) == weekly.week_label(weekly.last_week(pd.Timestamp(day))[0])


def test_monday_and_tuesday_report_the_same_week():
    assert ws.week_label(D(2026, 12, 7)) == ws.week_label(D(2026, 12, 8)) == "2026-49"


def test_monthly_on_first_monday_and_its_tuesday():
    assert ws.is_monthly(D(2026, 12, 7)) and ws.is_monthly(D(2026, 12, 8))  # Dec 7 is the first Monday
    assert not ws.is_monthly(D(2026, 12, 14)) and not ws.is_monthly(D(2026, 12, 15))
    assert ws.is_monthly(D(2027, 1, 5))  # Tuesday after Monday Jan 4


def test_tuesday_after_a_late_month_monday_is_not_monthly():
    assert not ws.is_monthly(D(2026, 12, 29))


def test_existing_report_skips_a_scheduled_run(tmp_path):
    (tmp_path / "weekly-2026-49.md").write_text("x")
    p = ws.plan(D(2026, 12, 8), "schedule", False, no_branch, tmp_path)
    assert p["skip"] == "true" and p["week"] == "2026-49"


def test_existing_branch_skips_a_scheduled_run(tmp_path):
    p = ws.plan(D(2026, 12, 7), "schedule", False, lambda w: w == "2026-49", tmp_path)
    assert p["skip"] == "true"


def test_nothing_existing_does_not_skip(tmp_path):
    p = ws.plan(D(2026, 12, 7), "schedule", False, lambda w: False, tmp_path)
    assert p["skip"] == "false" and p["monthly"] == "true"


def test_manual_run_never_skips(tmp_path):
    (tmp_path / "weekly-2026-49.md").write_text("x")
    p = ws.plan(D(2026, 12, 8), "workflow_dispatch", False, no_branch, tmp_path)
    assert p["skip"] == "false"
    assert ws.plan(D(2026, 12, 15), "workflow_dispatch", True, no_branch, tmp_path)["monthly"] == "true"
