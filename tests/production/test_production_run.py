"""production.run end to end on the synthetic market, with the DB calls replaced by in-memory stand-ins."""
import sys
import types

import pandas as pd
import pytest

from production import daily
from production.daily import first_seen, normalize
from production.state import State, resolve_live_start
from tests.production.test_production_daily import AS_OF, market

try:
    import sqlalchemy  # noqa: F401
    from production import run
except ImportError:  # .venv-prism has no DB driver; run only needs the names it calls, replaced below
    sys.modules["production.db"] = types.ModuleType("production.db")
    try:
        from production import run
    finally:
        del sys.modules["production.db"]

TODAY = AS_OF + pd.Timedelta(days=1)


class FakeDB:
    """The record as dbcp holds it: signals_meta's live_start, and the dates written."""

    def __init__(self, ohlcv):
        self.ohlcv, self.writes, self.schema = ohlcv, [], 0
        self.state = State(None, False, None)
        self.done = False

    def engine_from_env(self):
        return "engine"

    def utc_today(self):
        return TODAY.date()

    def read_record_state(self, engine):
        return self.state

    def day_is_done(self, engine, last_written):
        return self.done

    def read_first_seen(self, engine):
        return first_seen(self.ohlcv)

    def read_ohlcv(self, engine, start, end):
        d = normalize(self.ohlcv)
        return d[(d["date"] >= pd.Timestamp(start)) & (d["date"] <= pd.Timestamp(end))].reset_index(drop=True)

    def apply_schema(self, engine):
        self.schema += 1

    def upsert(self, engine, outputs, live_start):
        as_of = outputs.market["date"].iloc[0]
        live, _ = resolve_live_start(self.state, live_start, as_of)  # as production.db does in-transaction
        self.writes.append((outputs, pd.Timestamp(live_start)))
        self.state = State(live, True, max(as_of, self.state.last_date or as_of))
        return {"signals_market": len(outputs.market)}


@pytest.fixture(scope="module")
def mkt():
    return market()


@pytest.fixture
def fake(mkt, monkeypatch):
    monkeypatch.setattr(daily, "MIN_COINS", 50)  # the synthetic market has 108 coins
    f = FakeDB(mkt)
    monkeypatch.setattr(run, "db", f)
    return f


def test_dry_run_writes_nothing(fake, capsys):
    fake.state = State(pd.Timestamp("2024-06-01"), True, pd.Timestamp("2024-06-29"))
    assert run.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "as_of=2024-06-30 live_start=2024-06-01 first_run=False dry_run=True" in out
    assert "market:" in out and "watchlist:" in out
    assert fake.writes == [] and fake.schema == 0


def test_first_run_stores_live_start_and_the_next_run_keeps_it(fake, capsys):
    assert run.main(["--as-of", "2024-06-25"]) == 0
    assert fake.schema == 1 and len(fake.writes) == 1
    outputs, live_start = fake.writes[0]
    assert live_start == pd.Timestamp("2024-06-25") and fake.state.live_start == live_start
    assert outputs.market["rules_version"].iloc[0].startswith("A-B-k3-f50-L@")
    assert "first run: stored live_start = 2024-06-25" in capsys.readouterr().out
    assert run.main([]) == 0  # the scheduled run: no flag, nothing carried but the DB state
    outputs, live_start = fake.writes[1]
    assert live_start == pd.Timestamp("2024-06-25")
    eq = outputs.equity
    assert eq["date"].iloc[0] == live_start and eq["equity"].iloc[0] == 100.0 and eq["date"].iloc[-1] == AS_OF
    assert "first run" not in capsys.readouterr().out


def test_live_start_flag_sets_only_the_first_run(fake):
    assert run.main(["--live-start", "2024-05-01"]) == 0
    assert fake.writes[0][1] == pd.Timestamp("2024-05-01")
    assert run.main(["--live-start", "2024-05-01"]) == 0  # equal to the stored value: allowed
    assert run.main(["--live-start", "2024-05-02"]) == 1
    assert len(fake.writes) == 2


def test_record_without_stored_live_start_is_refused(fake):
    fake.state = State(None, True, pd.Timestamp("2024-06-29"))
    assert run.main([]) == 1 and fake.writes == []


def test_rewind_is_refused_rerun_allowed(fake):
    fake.state = State(pd.Timestamp("2024-06-01"), True, AS_OF)
    assert run.main(["--as-of", "2024-06-29"]) == 1
    assert fake.writes == []
    assert run.main(["--as-of", "2024-06-30"]) == 0


def test_failed_extra_still_writes_the_signals_and_exits_1(fake, monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise ValueError("bad data day")
    monkeypatch.setattr(daily, "dmv_reads", boom)
    assert run.main(["--as-of", "2024-06-30"]) == 1
    outputs, _ = fake.writes[0]
    assert outputs.dmv_reads is None and outputs.failed_extras == ["dmv_reads"]
    assert len(outputs.prism_market) == 1 and len(outputs.market) == 1 and len(outputs.equity) > 0
    out = capsys.readouterr().out
    assert "dmv_reads=FAILED" in out and "::error::extras failed and were not written: dmv_reads" in out
    assert run.main(["--as-of", "2024-06-30", "--dry-run"]) == 1


def test_partial_as_of_fails_and_writes_nothing(fake, mkt):
    fake.state = State(pd.Timestamp("2024-06-01"), True, pd.Timestamp("2024-06-28"))
    fake.ohlcv = mkt[~((mkt["timestamp"] == AS_OF.tz_localize("UTC")) & (mkt["slug"].str.startswith("n0")))]
    assert run.main(["--as-of", "2024-06-30"]) == 1
    assert fake.writes == []
    # without --as-of the partial day is skipped for the day before
    assert run.main(["--dry-run"]) == 0


def test_a_scheduled_run_with_nothing_new_reads_no_prices(fake, monkeypatch, capsys):
    fake.state = State(pd.Timestamp("2024-06-01"), True, AS_OF)
    fake.done = True
    monkeypatch.setattr(fake, "read_ohlcv", lambda *args: pytest.fail("read the price history"))
    assert run.main(["--skip-if-done"]) == 0
    assert fake.writes == [] and "nothing to do: 2024-06-30" in capsys.readouterr().out


def test_the_day_can_still_be_rewritten_by_hand(fake):
    fake.state = State(pd.Timestamp("2024-06-01"), True, AS_OF)
    fake.done = True
    assert run.main([]) == 0
    assert run.main(["--skip-if-done", "--as-of", "2024-06-30"]) == 0
    assert len(fake.writes) == 2


def test_a_price_feed_that_stopped_still_fails_the_scheduled_run(fake, monkeypatch):
    fake.state = State(pd.Timestamp("2024-06-01"), True, AS_OF)
    fake.done = True
    monkeypatch.setattr(fake, "utc_today", lambda: (AS_OF + pd.Timedelta(days=16)).date())
    assert run.main(["--skip-if-done"]) == 1
