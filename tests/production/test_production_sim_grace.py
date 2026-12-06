import numpy as np
import pytest

from tests.signals.test_signals_sim import Market, one


def test_grace_keeps_a_late_coin_open_at_its_last_close(monkeypatch):
    m = Market(n=12)
    m.signal(2, "aaa")
    m.bar(10, "aaa", 100, 101, 99, 97)
    m.bar(11, "aaa", *[np.nan] * 4)  # as_of's row is late
    research = one(m.run(monkeypatch))
    assert (research.exit_date, research.reason) == (m.idx[11], "delisted")
    res = m.run(monkeypatch, delist_grace_days=7)
    live = one(res)
    assert live.reason == "open" and live.exit_px == pytest.approx(97)
    assert res.equity["equity"].iloc[-1] == pytest.approx(res.equity["equity"].iloc[-2])


def test_grace_exits_as_delisted_after_seven_days_without_rows(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(6, "aaa", 100, 101, 99, 97)
    for d in range(7, 30):
        m.bar(d, "aaa", *[np.nan] * 4)
    t = one(m.run(monkeypatch, delist_grace_days=7))
    assert (t.exit_date, t.exit_px, t.reason) == (m.idx[14], 97, "delisted")
