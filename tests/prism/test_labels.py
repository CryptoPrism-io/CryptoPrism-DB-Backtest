import numpy as np
import pandas as pd
import pytest

from prism.labels import VOLUME_FLOOR_USD, labels

T0 = pd.Timestamp("2020-01-01")
AS_OF = pd.Timestamp("2022-01-01")  # far past every hand-written frame


def frame(offsets, closes, volumes=1e6, slug="coin"):
    offsets = np.asarray(offsets)
    n = len(offsets)
    closes = np.asarray(closes, dtype=float)
    return pd.DataFrame(
        {
            "slug": slug,
            "symbol": slug.upper(),
            "date": T0 + pd.to_timedelta(offsets, unit="D"),
            "open": closes,
            "high": closes,
            "low": closes,
            "close": closes,
            "volume": np.broadcast_to(np.asarray(volumes, dtype=float), n).copy(),
            "market_cap": 1e6,
        }
    )


def row_t(out, slug="coin", day=0):
    sel = out[(out.slug == slug) & (out.date == T0 + pd.Timedelta(days=day))]
    assert len(sel) == 1
    return sel.iloc[0]


def test_crash_is_more_than_half_lost_inside_90_days():
    # 100 on t, peak 150 at t+10, trough 70 at t+40, flat after
    days = np.arange(0, 101)
    closes = np.interp(days, [0, 10, 40, 100], [100, 150, 70, 70])
    out = labels(frame(days, closes), AS_OF)
    r = row_t(out)
    assert r.fwd_max_drawdown_90 == pytest.approx(70 / 150 - 1)
    assert r.crash  # -53%


def test_close_at_t_counts_as_a_peak():
    days = np.arange(0, 100)
    closes = np.full(100, 100.0)
    closes[30:] = 60.0
    r = row_t(labels(frame(days, closes), AS_OF))
    assert r.fwd_max_drawdown_90 == pytest.approx(-0.4)
    assert not r.crash


def test_drawdown_window_ends_at_t_plus_90():
    days = np.arange(0, 120)
    closes = np.full(120, 100.0)
    closes[91:] = 10.0  # crash happens at t+91, outside the window
    r = row_t(labels(frame(days, closes), AS_OF))
    assert r.fwd_max_drawdown_90 == pytest.approx(0.0)
    assert not r.crash


def test_death_needs_the_fall_and_the_silence():
    # last row at t+60 with close 15% of its 180-day peak, then no rows
    days = np.arange(0, 61)
    closes = np.full(61, 100.0)
    closes[60] = 15.0
    r = row_t(labels(frame(days, closes), AS_OF))
    assert r.death_180 and not r.left_list_180


def test_leaving_without_the_fall_is_not_death():
    # last row at t+60 with close 70% of peak, then no rows
    days = np.arange(0, 61)
    closes = np.full(61, 100.0)
    closes[60] = 70.0
    r = row_t(labels(frame(days, closes), AS_OF))
    assert r.left_list_180 and not r.death_180


def test_relisted_coin_is_not_dead():
    # gap of 45 days from t+20, rows again from t+65 to t+200
    days = np.r_[np.arange(0, 21), np.arange(65, 201)]
    r = row_t(labels(frame(days, np.full(len(days), 100.0)), AS_OF))
    assert not r.death_180
    assert not r.left_list_180


def test_volume_below_floor_for_30_days_is_death():
    # tracked, but daily dollar volume 5_000 for 30 days from t+50
    days = np.arange(0, 201)
    vol = np.full(201, 1e6)
    vol[50:80] = 5_000.0
    assert 5_000.0 < VOLUME_FLOOR_USD
    r = row_t(labels(frame(days, np.full(201, 100.0), vol), AS_OF))
    assert r.death_180
    assert not r.left_list_180


def test_volume_dip_of_15_days_is_not_death():
    days = np.arange(0, 201)
    vol = np.full(201, 1e6)
    vol[50:65] = 5_000.0  # 15 of 30 rows low: median = mean of a low and a high
    r = row_t(labels(frame(days, np.full(201, 100.0), vol), AS_OF))
    assert not r.death_180


def test_volume_window_with_under_20_rows_is_ignored():
    # 15 rows of tiny volume surrounded by gaps: window never has 20 rows
    days = np.r_[np.arange(0, 40), np.arange(60, 75), np.arange(120, 201)]
    vol = np.where((days >= 60) & (days < 75), 100.0, 1e6)
    r = row_t(labels(frame(days, np.full(len(days), 100.0), vol), AS_OF))
    assert not r.death_180


def test_volume_death_day_before_t_plus_30_does_not_count():
    # 16 low rows on t+0..t+15: the median is low on d=t+29 only, and d must be >= t+30
    days = np.arange(0, 201)
    vol = np.full(201, 1e6)
    vol[0:16] = 5_000.0
    r = row_t(labels(frame(days, np.full(201, 100.0), vol), AS_OF))
    assert not r.death_180


def test_horizon_past_the_data_is_unknown_not_false():
    days = np.arange(0, 301)
    as_of = T0 + pd.Timedelta(days=300)
    out = labels(frame(days, np.full(301, 100.0)), as_of)
    last = out[out.date > as_of - pd.Timedelta(days=90)]
    assert len(last) == 90
    assert np.isnan(last.fwd_max_drawdown_90).all()
    assert last.crash.isna().all()
    assert np.isnan(last.fwd_return_90).all()
    last180 = out[out.date > as_of - pd.Timedelta(days=180)]
    assert last180.death_180.isna().all()
    assert last180.left_list_180.isna().all()
    known = out[out.date <= as_of - pd.Timedelta(days=180)]
    assert known.death_180.notna().all() and not known.death_180.any()
    assert str(out.crash.dtype) == "boolean"
    assert str(out.death_180.dtype) == "boolean"
    assert str(out.left_list_180.dtype) == "boolean"


def test_silent_coin_past_as_of_horizon_has_unknown_death():
    # went silent at t+60 and a fall to 15%, but t+180 > as_of
    days = np.arange(0, 61)
    closes = np.full(61, 100.0)
    closes[60] = 15.0
    as_of = T0 + pd.Timedelta(days=100)
    r = row_t(labels(frame(days, closes), as_of))
    assert pd.isna(r.death_180)
    assert pd.isna(r.left_list_180)
    assert not np.isnan(r.fwd_max_drawdown_90)  # t+90 <= as_of is still known


def test_fwd_return_90_uses_last_row_at_or_before_t_plus_90():
    days = np.r_[np.arange(0, 80), [85, 95, 120]]
    closes = np.r_[np.full(80, 100.0), [130.0, 500.0, 500.0]]
    r = row_t(labels(frame(days, closes), AS_OF))
    assert r.fwd_return_90 == pytest.approx(0.3)


def test_fwd_vol_30_matches_std_of_log_returns_and_needs_20():
    rng = np.random.default_rng(1)
    days = np.arange(0, 100)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 100)))
    out = labels(frame(days, closes), AS_OF)
    lr = np.diff(np.log(closes))
    assert row_t(out).fwd_vol_30 == pytest.approx(lr[0:30].std(ddof=1))  # returns of days 1..30
    # only 19 returns in (t, t+30]: 11 rows missing
    days2 = np.r_[0, np.arange(1, 20), np.arange(31, 100)]
    out2 = labels(frame(days2, np.full(len(days2), 100.0)), AS_OF)
    assert np.isnan(row_t(out2).fwd_vol_30)


def test_fwd_vol_30_skips_returns_across_gaps():
    days = np.r_[np.arange(0, 15), np.arange(16, 100)]  # gap at day 15
    rng = np.random.default_rng(2)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, len(days))))
    r = row_t(labels(frame(days, closes), AS_OF))
    lr = np.diff(np.log(closes))
    d = np.diff(days)
    window = [lr[i] for i in range(len(lr)) if 1 <= days[i + 1] <= 30 and d[i] == 1]
    assert len(window) == 28
    assert r.fwd_vol_30 == pytest.approx(np.std(window, ddof=1))


def test_slugs_do_not_leak_into_each_other():
    a = frame(np.arange(0, 61), np.r_[np.full(60, 100.0), 15.0], slug="a")
    b = frame(np.arange(0, 301), np.full(301, 100.0), slug="b")
    out = labels(pd.concat([b, a], ignore_index=True), AS_OF)
    assert row_t(out, "a").death_180
    assert not row_t(out, "b").death_180


def test_non_positive_close_rows_are_dropped():
    days = np.arange(0, 101)
    closes = np.full(101, 100.0)
    closes[10] = 0.0
    out = labels(frame(days, closes), AS_OF)
    assert (out.date != T0 + pd.Timedelta(days=10)).all()
    assert row_t(out).fwd_max_drawdown_90 == pytest.approx(0.0)


def test_last_row_days_180_is_days_to_last_row_within_180():
    days = np.r_[np.arange(0, 60), [100, 175, 200]]
    out = labels(frame(days, np.full(len(days), 100.0)), AS_OF)
    assert row_t(out).last_row_days_180 == 175
    assert row_t(out, day=59).last_row_days_180 == 200 - 59  # t+180 = 239 -> last row is 200


def test_last_row_days_180_is_unknown_past_as_of():
    days = np.arange(0, 101)
    r = row_t(labels(frame(days, np.full(101, 100.0)), T0 + pd.Timedelta(days=100)))
    assert pd.isna(r.last_row_days_180)


def _fall_then_silence(last_offset):
    # rows t .. t+last_offset, the last close 15% of the peak, then no rows
    days = np.arange(0, last_offset + 1)
    closes = np.full(len(days), 100.0)
    closes[-1] = 15.0
    return labels(frame(days, closes), AS_OF)


def test_silence_death_boundary_l_at_t_plus_150_vs_151():
    at150 = row_t(_fall_then_silence(150))
    assert at150.death_180 and at150.death_by_silence and not at150.left_list_180
    at151 = row_t(_fall_then_silence(151))
    assert not at151.death_180 and not at151.death_by_silence and not at151.left_list_180


def test_death_is_known_when_t_plus_180_equals_as_of():
    out = labels(frame(np.arange(0, 61), np.r_[np.full(60, 100.0), 15.0]), T0 + pd.Timedelta(days=180))
    assert row_t(out).death_180
    out = labels(frame(np.arange(0, 61), np.r_[np.full(60, 100.0), 15.0]), T0 + pd.Timedelta(days=179))
    assert pd.isna(row_t(out).death_180)


def _low_run(n_low):
    # high rows t..t+39, n_low low-volume rows from t+100, high rows again t+160..t+200
    days = np.r_[np.arange(0, 40), np.arange(100, 100 + n_low), np.arange(160, 201)]
    vol = np.where((days >= 100) & (days < 100 + n_low), 100.0, 1e6)
    return row_t(labels(frame(days, np.full(len(days), 100.0), vol), AS_OF))


def test_volume_window_boundary_19_vs_20_rows():
    assert not _low_run(19).death_180
    r = _low_run(20)
    assert r.death_180 and r.death_by_volume and not r.death_by_silence


def test_death_causes_are_reported_and_unknown_past_as_of():
    out = labels(frame(np.arange(0, 61), np.r_[np.full(60, 100.0), 15.0]), T0 + pd.Timedelta(days=100))
    r = row_t(out)
    assert pd.isna(r.death_by_silence) and pd.isna(r.death_by_volume)
    assert str(out.death_by_volume.dtype) == "boolean"


def test_fwd_return_90_is_nan_when_no_row_follows_within_90_days():
    days = np.r_[0, np.arange(91, 200)]
    r = row_t(labels(frame(days, np.full(len(days), 100.0)), AS_OF))
    assert np.isnan(r.fwd_return_90)
