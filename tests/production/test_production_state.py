import pandas as pd
import pytest

from production.state import EMPTY, State, StateError, resolve_live_start

D = pd.Timestamp


def test_first_run_takes_flag_or_as_of():
    assert resolve_live_start(EMPTY, None, "2026-12-05") == (D("2026-12-05"), True)
    assert resolve_live_start(EMPTY, "2026-12-01", "2026-12-05") == (D("2026-12-01"), True)
    with pytest.raises(StateError, match="after as_of"):
        resolve_live_start(EMPTY, "2026-12-06", "2026-12-05")


def test_stored_live_start_wins():
    s = State(D("2026-12-01"), True, D("2026-12-05"))
    assert resolve_live_start(s, None, "2026-12-06") == (D("2026-12-01"), False)
    assert resolve_live_start(s, "2026-12-01", "2026-12-06") == (D("2026-12-01"), False)
    with pytest.raises(StateError, match="differs from the stored"):
        resolve_live_start(s, "2026-12-02", "2026-12-06")


def test_equity_without_meta_refused():
    with pytest.raises(StateError, match="no live_start but signals_equity has rows"):
        resolve_live_start(State(None, True, D("2026-12-05")), None, "2026-12-06")


def test_rewind_refused_same_day_allowed():
    s = State(D("2026-12-01"), True, D("2026-12-05"))
    assert resolve_live_start(s, None, "2026-12-05") == (D("2026-12-01"), False)
    with pytest.raises(StateError, match="before the last written date 2026-12-05"):
        resolve_live_start(s, None, "2026-12-04")
