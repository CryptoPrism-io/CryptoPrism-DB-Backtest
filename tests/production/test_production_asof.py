"""as_of selection (Ruling S4: relative completeness) and UTC first_seen."""
import pandas as pd
import pytest

from production import daily
from production.daily import StaleData, first_seen, pick_as_of, prism_ranks, universe_by_day
from tests.production.test_production_daily import AS_OF, HISTORY_DAYS, LIVE, market

TODAY = (AS_OF + pd.Timedelta(days=1)).date()
AS_OF_UTC = AS_OF.tz_localize("UTC")


@pytest.fixture(scope="module")
def mkt():
    m = market()
    m = m[m["timestamp"] >= (LIVE - pd.Timedelta(days=HISTORY_DAYS)).tz_localize("UTC")]
    seen = first_seen(market())
    univ = universe_by_day(m, seen).loc[AS_OF - pd.Timedelta(days=1)]
    return m, seen, set(univ.index[univ.fillna(False).astype(bool)])


@pytest.fixture(autouse=True)
def small_min(monkeypatch):
    monkeypatch.setattr(daily, "MIN_COINS", 50)  # the synthetic market has 108 coins


def drop(m, slugs, day=AS_OF_UTC):
    return m[~(m["slug"].isin(slugs) & (m["timestamp"] == day))]


def test_complete_latest_day_is_as_of(mkt):
    m, seen, _ = mkt
    assert pick_as_of(m, TODAY, seen) == AS_OF


def test_ninety_percent_day_falls_back(mkt, caplog):
    m, seen, univ = mkt
    outside = sorted(set(m["slug"]) - univ)
    assert len(outside) == 8  # 100 of 108 left: coverage 0.926, every top-100 coin present
    with caplog.at_level("WARNING"):
        assert pick_as_of(drop(m, outside), TODAY, seen) == AS_OF - pd.Timedelta(days=1)
    assert "coverage 0.926" in caplog.text and "top-100 missing []" in caplog.text


def test_day_missing_one_top100_coin_falls_back(mkt, caplog):
    m, seen, univ = mkt
    gone = sorted(univ - {"bitcoin"})[0]
    with caplog.at_level("WARNING"):
        assert pick_as_of(drop(m, [gone]), TODAY, seen) == AS_OF - pd.Timedelta(days=1)
    assert f"top-100 missing ['{gone}']" in caplog.text


def test_partial_today_falls_back_to_yesterday(mkt):
    m, seen, _ = mkt
    today = m[m["timestamp"] == AS_OF_UTC].head(30).assign(timestamp=AS_OF_UTC + pd.Timedelta(days=1))
    assert pick_as_of(pd.concat([m, today]), TODAY, seen) == AS_OF


def test_stale_and_no_complete_day_raise(mkt):
    m, seen, univ = mkt
    with pytest.raises(StaleData, match="older than 2 days"):
        pick_as_of(m, (AS_OF + pd.Timedelta(days=3)).date(), seen)
    u = sorted(univ - {"bitcoin"})
    bad = m
    for lag in range(3):  # each of the last three days loses top-100 coins the day before had
        bad = drop(bad, u[5 * lag:5 * lag + 5], AS_OF_UTC - pd.Timedelta(days=lag))
    with pytest.raises(StaleData, match="no complete OHLCV date"):
        pick_as_of(bad, TODAY, seen)


def test_first_seen_intraday_tz_aware_equals_midnight(mkt):
    m, seen, _ = mkt
    d = daily.normalize(m)
    base = prism_ranks(d, seen)
    for shifted in (seen.dt.tz_localize("UTC") + pd.Timedelta(hours=13, minutes=45),
                    (seen.dt.tz_localize("UTC") + pd.Timedelta(hours=13, minutes=45)).dt.tz_convert("Asia/Kolkata"),
                    seen + pd.Timedelta(hours=23)):
        pd.testing.assert_frame_equal(prism_ranks(d, shifted), base)
