from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from portfolio.metrics import metrics
from signals import sim
from signals.data import raw_jump
from signals.sim import Config, simulate

FEE = 0.002


class Market:
    """Hand-built market: flat bars at 100 (high 101, low 99), atr 5 so R = 10 at k = 2."""

    def __init__(self, n=30, slugs=("aaa", "bbb", "ccc")):
        self.idx = pd.date_range("2024-01-01", periods=n, freq="D")
        self.slugs = list(slugs)
        w = lambda v: pd.DataFrame(v, index=self.idx, columns=self.slugs, dtype=float)
        self.px = {"open": w(100.0), "high": w(101.0), "low": w(99.0), "close": w(100.0)}
        self.atr, self.ma50 = w(5.0), w(50.0)
        self.strength = {"long": w(np.nan), "short": w(np.nan)}
        self.grade, self.dd90 = w(50.0), w(-0.5)
        self.raw = {}  # (day, slug, field) -> raw value that differs from the cleaned one
        self.shortable = w(1.0).astype(bool)
        self.universe = w(1.0).astype(bool)
        self.btc = pd.DataFrame({"btc_close": 2.0, "btc_ma200": 1.0, "btc_vol30": 0.01, "btc_vol30_p80": 0.02},
                                index=self.idx)

    def bar(self, d, slug, o, h, l, c):
        for k, v in zip(("open", "high", "low", "close"), (o, h, l, c)):
            self.px[k].loc[self.idx[d], slug] = v

    def bear_from(self, d):
        self.btc.loc[self.idx[d]:, "btc_close"] = 0.5

    def signal(self, d, slug, strength=1.0, side="long"):
        self.strength[side].loc[self.idx[d], slug] = strength

    def build(self, monkeypatch):
        p = {k: v.copy() for k, v in self.px.items()}
        for (d, slug, k), v in self.raw.items():
            p[k].loc[self.idx[d], slug] = v
        grades = self.grade.stack().rename("grade").rename_axis(["date", "slug"]).reset_index()
        inp = SimpleNamespace(**p, **{f"{k}_c": v.copy() for k, v in self.px.items()}, volume=p["close"] * 0 + 1e6,
                              raw_jump=raw_jump(p["close"]), universe=self.universe, shortable=self.shortable,
                              grades=grades[["slug", "date", "grade"]])
        feat = {"atr14": self.atr, "ma50": self.ma50, "dd90": self.dd90, "btc": self.btc,
                "breadth50": pd.Series(0.6, index=self.idx)}
        monkeypatch.setattr(sim, "_strength", lambda inp_, feat_, kind, side, floor: self.strength[side])
        return inp, feat

    def run(self, monkeypatch, cfg=None, **kw):
        inp, feat = self.build(monkeypatch)
        cfg = cfg or Config(regime="A", entry="R", k=2.0, risk_floor=None, book="long")
        return simulate(inp, feat, cfg, self.idx[0], self.idx[-1], **kw)


LS = Config(regime="A", entry="R", k=2.0, risk_floor=None, book="long_short")


def one(res):
    assert len(res.trades) == 1
    return res.trades.iloc[0]


def test_entry_fills_next_open(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(3, "aaa", 103, 104, 102, 103)
    t = one(m.run(monkeypatch))
    assert t.entry_date == m.idx[3]
    assert t.entry_px == 103 and t.stop0 == 93
    assert t.units == pytest.approx(0.1)


def test_no_entry_without_next_open(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(3, "aaa", np.nan, 101, 99, 100)
    assert m.run(monkeypatch).trades.empty


def test_long_stop_gap_fills_at_open(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(5, "aaa", 85, 86, 80, 84)
    t = one(m.run(monkeypatch))
    assert (t.exit_date, t.exit_px, t.reason) == (m.idx[5], 85, "stop")


def test_short_stop_gap_up_fills_at_open(monkeypatch):
    m = Market()
    m.bear_from(0)
    m.ma50.loc[:, :] = 200.0
    m.signal(2, "aaa", side="short")
    m.bar(5, "aaa", 115, 120, 114, 116)
    t = one(m.run(monkeypatch, LS))
    assert t.side == "short" and t.stop0 == 110
    assert (t.exit_date, t.exit_px, t.reason) == (m.idx[5], 115, "stop")


def test_long_intraday_stop_fills_at_stop(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(5, "aaa", 98, 99, 85, 95)
    t = one(m.run(monkeypatch))
    assert (t.exit_date, t.exit_px) == (m.idx[5], 90)


def test_stop_checked_before_target_same_day(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(5, "aaa", 100, 125, 85, 110)
    t = one(m.run(monkeypatch))
    assert (t.exit_px, t.reason) == (90, "stop")
    assert t.r_multiple == pytest.approx(-1.0)


def test_partial_at_2R_then_breakeven_and_trail(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(5, "aaa", 105, 121, 104, 118)  # half off at 120; trail 118 - 10 = 108
    m.bar(6, "aaa", 118, 126, 110, 125)  # low 110 > 108: holds; trail 125 - 10 = 115
    m.bar(7, "aaa", 120, 121, 114, 116)  # low 114 <= 115
    t = one(m.run(monkeypatch))
    assert (t.exit_date, t.reason) == (m.idx[7], "trail")
    assert t.exit_px == pytest.approx((0.05 * 120 + 0.05 * 115) / 0.1)
    assert t.r_multiple == pytest.approx(1.75)


def test_breakeven_stop_after_partial(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(5, "aaa", 105, 121, 104, 105)  # half at 120; trail 105 - 10 = 95 < entry, stop stays 100
    m.bar(6, "aaa", 103, 104, 99, 100)  # low 99 <= 100
    t = one(m.run(monkeypatch))
    assert (t.exit_date, t.reason) == (m.idx[6], "trail")
    assert t.exit_px == pytest.approx((120 + 100) / 2)


def test_time_stop_21_days(monkeypatch):
    m = Market(n=30)
    m.signal(2, "aaa")
    t = one(m.run(monkeypatch))
    # entered on day 3; day 24 is 21 days later with no +1R, so it leaves at day 25's open
    assert (t.exit_date, t.reason) == (m.idx[25], "time")


def test_time_stop_skipped_after_1R(monkeypatch):
    m = Market(n=30)
    m.signal(2, "aaa")
    m.bar(4, "aaa", 100, 111, 99, 100)
    assert one(m.run(monkeypatch)).reason == "open"


def test_trend_break_exits_next_open(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.ma50.loc[m.idx[6], "aaa"] = 100.5
    t = one(m.run(monkeypatch))
    assert (t.exit_date, t.reason) == (m.idx[7], "trend")


def test_regime_flip_exits(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.signal(8, "bbb", side="short")
    m.bear_from(6)
    res = m.run(monkeypatch)  # long-only: no shorts in the bear
    t = one(res)
    assert (t.exit_date, t.exit_px, t.reason) == (m.idx[7], 100, "regime")
    assert res.equity["cash"].iloc[-1] == pytest.approx(1.0)


def test_slots_cap_and_strength_ranking(monkeypatch):
    slugs = ["a", "b", "c", "d", "e", "f", "g"]
    m = Market(slugs=slugs)
    m.btc["btc_vol30"] = 0.05  # regime B, high vol: 5 slots
    for s, v in zip(slugs, [1, 5, 3, 3, 3, 9, 3]):  # three-way tie at the cut: slug ascending wins
        m.signal(2, s, v)
    m.signal(4, "a", 100)  # all 5 slots taken
    res = m.run(monkeypatch, Config(regime="B", entry="R", k=2.0, risk_floor=None, book="long"))
    assert sorted(res.trades["slug"]) == ["b", "c", "d", "e", "f"]
    assert (res.trades["entry_date"] == m.idx[3]).all()


def test_no_entry_in_held_coin(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.signal(5, "aaa")
    assert len(m.run(monkeypatch).trades) == 1


def test_risk_sizing_1pct_and_20pct_cap(monkeypatch):
    m = Market()
    m.atr.loc[:, "bbb"] = 1.0  # R = 2: risk sizing asks 0.5 units = 50 notional, cap is 20
    m.signal(2, "aaa")
    m.signal(2, "bbb")
    tr = m.run(monkeypatch).trades.set_index("slug")
    assert tr.loc["aaa", "units"] * 10 == pytest.approx(1.0)  # 1% of 100 to the stop
    assert tr.loc["bbb", "units"] * 100 == pytest.approx(20.0)


def test_gross_cap_skips_entry(monkeypatch):
    slugs = [f"s{i}" for i in range(11)]
    m = Market(slugs=slugs)
    m.atr.loc[:, :] = 2.4  # R = 4.8: every trade is capped at 20% notional, stop at 95.2
    for s in slugs[:10]:
        m.signal(2, s)
        for d in range(4, 30):
            m.bar(d, s, 95.5, 96, 95.5, 95.5)
    m.ma50.loc[m.idx[4], "s0"] = 96.0  # s0 leaves at day 5's open, freeing a slot
    m.signal(4, "s10")
    res = m.run(monkeypatch)
    # day 4: 9 staying trades are 171.9 gross on about 90.6 equity, so a new 18.1 would pass 200%
    assert len(res.trades) == 10 and "s10" not in set(res.trades["slug"])
    assert res.trades.set_index("slug").loc["s0", "reason"] == "trend"
    m.atr.loc[:, "s10"] = 100.0  # a small trade (0.9 notional) fits under the cap
    assert "s10" in set(m.run(monkeypatch).trades["slug"])


def test_funding_only_on_shorts(monkeypatch):
    m = Market(n=15)
    m.ma50.loc[:, :] = 200.0
    m.bear_from(0)
    m.signal(2, "aaa", side="short")
    short = one(m.run(monkeypatch, LS, funding=0.10))
    days = 15 - 3  # held at the close of days 3..14
    assert short.funding == pytest.approx(days * 0.10 / 365 * 0.1 * 100)

    m2 = Market(n=15)
    m2.signal(2, "aaa")
    assert one(m2.run(monkeypatch, LS, funding=0.10)).funding == 0.0


def test_costs_both_sides(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    m.bar(5, "aaa", 85, 86, 80, 84)
    res = m.run(monkeypatch)
    t = one(res)
    fees = FEE * (0.1 * 100 + 0.1 * 85)
    assert t.fees == pytest.approx(fees)
    assert t.pnl == pytest.approx(-1.5 - fees)
    assert res.equity["equity"].iloc[-1] == pytest.approx(100 - 1.5 - fees)
    assert res.equity["turnover"].iloc[3] == pytest.approx(10 / res.equity["equity"].iloc[3])


def test_delisted_exits_at_last_close(monkeypatch):
    m = Market()
    m.signal(2, "aaa")
    for d in range(7, 30):
        m.bar(d, "aaa", *[np.nan] * 4)
    m.bar(6, "aaa", 100, 101, 99, 97)
    t = one(m.run(monkeypatch))
    assert (t.exit_date, t.exit_px, t.reason) == (m.idx[7], 97, "delisted")


def random_market():
    slugs = [f"c{i:02d}" for i in range(20)]
    m = Market(n=20, slugs=slugs)
    m.shortable.loc[:, slugs[10:]] = False
    m.bear_from(10)
    for s in ("c00", "c01"):
        m.signal(2, s)
    m.signal(5, "c02")
    for s in ("c03", "c04", "c05"):
        m.signal(11, s, side="short")
    m.ma50.loc[m.idx[10]:, :] = 200.0
    m.ma50.loc[:m.idx[9], :] = 50.0
    return m


def test_random_mode_same_daily_open_counts_and_reproducible(monkeypatch):
    m = random_market()
    real = m.run(monkeypatch, LS)
    assert real.open_counts["long"].sum() == 3 and real.open_counts["short"].sum() == 3
    a = m.run(monkeypatch, LS, random_seed=7)
    b = m.run(monkeypatch, LS, random_seed=7, open_counts=real.open_counts)
    pd.testing.assert_frame_equal(a.trades, b.trades)
    pd.testing.assert_frame_equal(a.equity, b.equity)
    assert a.shortfall == 0
    got = a.trades.groupby(["entry_date", "side"]).size().unstack(fill_value=0)
    got = got.reindex(index=real.open_counts.index, columns=["long", "short"], fill_value=0)
    pd.testing.assert_frame_equal(got, real.open_counts, check_names=False, check_dtype=False)
    shorts = a.trades[a.trades["side"] == "short"]
    assert shorts["slug"].isin([f"c{i:02d}" for i in range(10)]).all()
    seeds = {tuple(m.run(monkeypatch, LS, random_seed=s, open_counts=real.open_counts).trades["slug"])
             for s in range(5)}
    assert len(seeds) > 1


def test_equity_matches_trade_log_pnl(monkeypatch):
    m = random_market()
    m.bar(4, "c00", 105, 125, 104, 122)  # partial on a long
    m.bar(13, "c03", 95, 96, 70, 75)  # partial on a short
    res = m.run(monkeypatch, LS, funding=0.30)
    assert (res.trades["funding"] > 0).any()
    assert res.equity["equity"].iloc[-1] - 100 == pytest.approx(res.trades["pnl"].sum(), abs=1e-9)
    assert np.isfinite(metrics(res.equity)["sharpe"])


REAL = Path("data/portfolio/panel_fixed_0.5.parquet")


@pytest.mark.skipif(not REAL.exists(), reason="sealed data not present")
def test_real_data_2019_equity_matches_trade_log():
    from signals.data import load
    from signals.features import features

    inp = load()
    feat = features(inp)
    res = simulate(inp, feat, Config("A", "ALL", 2.0, None, "long_short"), "2019-01-01", "2019-12-31")
    assert len(res.trades) > 0
    assert res.equity.index[0] == pd.Timestamp("2019-01-01") and res.equity.index[-1] == pd.Timestamp("2019-12-31")
    gap = res.equity["equity"].iloc[-1] - 100 - res.trades["pnl"].sum()
    assert abs(gap) < 1e-6 * 100
    assert set(metrics(res.equity)) >= {"sharpe", "max_dd"}


def test_random_mode_uses_the_real_gates(monkeypatch):
    m = random_market()
    slugs = m.slugs
    m.grade.loc[:, slugs[4:]] = 40.0  # under the long floor
    m.grade.loc[:, "c04"] = np.nan  # a missing grade fails the floor
    m.dd90.loc[:, slugs[6:]] = -0.1  # with grade 40 >= 30: fails the short filter
    cfg = Config(regime="A", entry="R", k=2.0, risk_floor=50.0, book="long_short")
    real = m.run(monkeypatch, cfg)
    longs, shorts = set(), set()
    for seed in range(20):
        tr = m.run(monkeypatch, cfg, random_seed=seed, open_counts=real.open_counts).trades
        longs |= set(tr.loc[tr["side"] == "long", "slug"])
        shorts |= set(tr.loc[tr["side"] == "short", "slug"])
    assert longs == {"c00", "c01", "c02", "c03"}
    assert shorts == {"c00", "c01", "c02", "c03", "c04", "c05"}


def sized_entry(monkeypatch, raw_close_aaa=None):
    m = Market()
    m.signal(2, "aaa")
    m.signal(5, "bbb")
    if raw_close_aaa is not None:
        m.raw[(5, "aaa", "close")] = raw_close_aaa
    return m.run(monkeypatch).trades.set_index("slug").loc["bbb", "units"]


def test_bad_print_on_held_coin_does_not_change_new_size(monkeypatch):
    base = sized_entry(monkeypatch)
    assert base == pytest.approx(0.01 * (100 - FEE * 10) / 10)
    assert sized_entry(monkeypatch, 5000.0) == pytest.approx(base)  # a jump day keeps the last good raw close


def test_sizing_marks_on_raw_not_cleaned_close(monkeypatch):
    # raw 60 is not a jump, so it is the causal mark even though the cleaned close stays 100
    assert sized_entry(monkeypatch, 60.0) == pytest.approx(0.01 * (100 - FEE * 10 - 0.1 * 40) / 10)


def test_one_r_flag_ignores_bad_raw_high(monkeypatch):
    m = Market(n=30)
    m.signal(2, "aaa")
    m.raw[(4, "aaa", "high")] = 2000.0  # over 10x the previous raw close
    t = one(m.run(monkeypatch))
    assert (t.exit_date, t.reason) == (m.idx[25], "time")


def test_random_slot_cap_option(monkeypatch):
    slugs = [f"s{i:02d}" for i in range(20)]
    m = Market(n=12, slugs=slugs)
    m.btc["btc_vol30"] = 0.05  # regime B, high vol: 5 slots
    for s in slugs[:5]:
        m.signal(2, s)
        m.ma50.loc[m.idx[3], s] = 200.0  # the real picks leave at day 4's open
    for s in slugs[5:10]:
        m.signal(4, s)
    cfg = Config(regime="B", entry="R", k=2.0, risk_floor=None, book="long")
    real = m.run(monkeypatch, cfg)
    assert real.open_counts["long"].sum() == 10
    capped = m.run(monkeypatch, cfg, random_seed=3, open_counts=real.open_counts)
    free = m.run(monkeypatch, cfg, random_seed=3, open_counts=real.open_counts, random_slot_cap=False)
    assert capped.shortfall > 0
    assert free.shortfall == 0 and len(free.trades) == 10


def test_random_pick_blocked_by_gross_cap_passes_to_next_coin(monkeypatch):
    slugs = [f"s{i:02d}" for i in range(15)]
    m = Market(slugs=slugs)
    m.atr.loc[:, :] = 2.4  # 20%-capped trades, as in test_gross_cap_skips_entry
    m.atr.loc[:, "s10"] = 100.0  # the only late coin small enough to fit under 200%
    m.universe.loc[:m.idx[3], slugs[10:]] = False
    for s in slugs[:10]:
        m.signal(2, s)
        for d in range(4, 30):
            m.bar(d, s, 95.5, 96, 95.5, 95.5)
    m.ma50.loc[m.idx[4], "s00"] = 96.0
    m.signal(4, "s10")
    real = m.run(monkeypatch)
    assert "s10" in set(real.trades["slug"])
    for seed in range(8):
        res = m.run(monkeypatch, random_seed=seed, open_counts=real.open_counts)
        assert res.shortfall == 0 and "s10" in set(res.trades["slug"])
