"""production.run end to end on the synthetic market, with the DB calls replaced by in-memory stand-ins."""
import sys
import types

import pandas as pd
import pytest

from production import daily
from production.daily import first_seen, normalize
from tests.production.test_production_daily import AS_OF, market

try:
    import sqlalchemy  # noqa: F401
except ImportError:  # .venv-prism has no DB driver; run only needs the names it calls, replaced below
    sys.modules.setdefault("production.db", types.ModuleType("production.db"))
from production import run  # noqa: E402

TODAY = AS_OF + pd.Timedelta(days=1)


class FakeDB:
    def __init__(self, ohlcv):
        self.ohlcv, self.writes, self.schema = ohlcv, [], 0

    def engine_from_env(self):
        return "engine"

    def utc_today(self):
        return TODAY.date()

    def read_first_seen(self, engine):
        return first_seen(self.ohlcv)

    def read_ohlcv(self, engine, start, end):
        d = normalize(self.ohlcv)
        return d[(d["date"] >= pd.Timestamp(start)) & (d["date"] <= pd.Timestamp(end))].reset_index(drop=True)

    def apply_schema(self, engine):
        self.schema += 1

    def upsert(self, engine, outputs, live_start):
        self.writes.append((outputs, pd.Timestamp(live_start)))
        return {"signals_market": len(outputs.market)}


@pytest.fixture(scope="module")
def mkt():
    return market()


@pytest.fixture
def env(mkt, monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "MIN_COINS", 50)  # the synthetic market has 108 coins
    monkeypatch.setattr(run, "LIVE_START_FILE", tmp_path / "LIVE_START")
    fake = FakeDB(mkt)
    monkeypatch.setattr(run, "db", fake)
    return fake, tmp_path / "LIVE_START"


def test_dry_run_writes_nothing(env, capsys):
    fake, live_file = env
    live_file.write_text("2024-06-01\n")
    assert run.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "as_of=2024-06-30 live_start=2024-06-01 first_run=False dry_run=True" in out
    assert "market:" in out and "watchlist:" in out
    assert fake.writes == [] and fake.schema == 0


def test_first_run_writes_and_records_live_start(env, capsys):
    fake, live_file = env
    assert run.main([]) == 0
    assert fake.schema == 1 and len(fake.writes) == 1
    outputs, live_start = fake.writes[0]
    assert live_start == AS_OF and outputs.market["date"].iloc[0] == AS_OF
    assert outputs.market["rules_version"].iloc[0].startswith("A-B-k3-f50-L@")
    assert live_file.read_text() == "2024-06-30\n"
    assert "first run" in capsys.readouterr().out


def test_live_start_flag_wins_and_file_is_kept(env):
    fake, live_file = env
    live_file.write_text("2024-06-01\n")
    assert run.main(["--live-start", "2024-05-01"]) == 0
    assert fake.writes[0][1] == pd.Timestamp("2024-05-01")
    assert live_file.read_text() == "2024-06-01\n"


def test_partial_as_of_fails_and_writes_nothing(env, mkt):
    fake, live_file = env
    live_file.write_text("2024-06-01\n")
    fake.ohlcv = mkt[~((mkt["timestamp"] == AS_OF.tz_localize("UTC")) & (mkt["slug"].str.startswith("n0")))]
    assert run.main(["--as-of", "2024-06-30"]) == 1
    assert fake.writes == []
    # without --as-of the partial day is skipped for the day before
    assert run.main(["--dry-run"]) == 0
