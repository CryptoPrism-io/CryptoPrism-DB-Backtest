"""The live record's state in dbcp, and the rules a run must meet against it (Ruling S6).

live_start is kept in signals_meta, written once by the first run in the same transaction as the tables.
"""
from dataclasses import dataclass

import pandas as pd


class StateError(Exception):
    """dbcp's signals tables disagree with this run: write nothing."""


@dataclass
class State:
    live_start: pd.Timestamp | None  # signals_meta 'live_start'
    has_equity: bool  # signals_equity has rows
    last_date: pd.Timestamp | None  # MAX(signals_market.date)


EMPTY = State(None, False, None)


def resolve_live_start(state: State, flag, as_of) -> tuple[pd.Timestamp, bool]:
    """(live_start, first_run). The stored live_start wins; --live-start only sets it on the first run.
    Refuse a stored/flag mismatch, a record without a stored live_start, and an as_of before the last
    written date (a rewind would cut the record short); re-running the last date is allowed."""
    as_of = pd.Timestamp(as_of)
    flag = pd.Timestamp(flag) if flag else None
    if state.live_start is not None:
        if flag is not None and flag != state.live_start:
            raise StateError(f"--live-start {flag.date()} differs from the stored live_start "
                             f"{state.live_start.date()}")
        live, first = state.live_start, False
    elif state.has_equity:
        raise StateError("signals_meta has no live_start but signals_equity has rows: restore the meta row "
                         "before running")
    else:
        live, first = (flag if flag is not None else as_of), True
    if state.last_date is not None and as_of < state.last_date:
        raise StateError(f"as_of {as_of.date()} is before the last written date {state.last_date.date()}")
    if live > as_of:
        raise StateError(f"live_start {live.date()} is after as_of {as_of.date()}")
    return live, first
