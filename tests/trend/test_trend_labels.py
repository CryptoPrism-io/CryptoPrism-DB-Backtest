import numpy as np
import pandas as pd
import pytest

from trend.labels import forward_labels, skip_day_labels

START = pd.Timestamp("2021-01-01")


def _coin(slug, closes, start=START):
    dates = pd.date_range(start, periods=len(closes), freq="D")
    return pd.DataFrame({"slug": slug, "date": dates, "close": np.asarray(closes, float)})


def _linear(slug, final_ret, n=40):
    # flat at 100, then jumps so the close on day 14 is 100*(1+final_ret)
    c = np.full(n, 100.0)
    c[14:] = 100 * (1 + final_ret)
    return _coin(slug, c)


def _graded(ohlcv, slugs):
    g = ohlcv[["slug", "date"]].copy()
    g["graded"] = g["slug"].isin(slugs)
    return g


def _at(out, slug, date=START):
    return out[(out.slug == slug) & (out.date == date)].iloc[0]


AS_OF = START + pd.Timedelta(days=39)


def test_relative_return_subtracts_the_day_median():
    ohlcv = pd.concat([_linear("a", 0.10), _linear("b", 0.0), _linear("c", -0.10)])
    out = forward_labels(ohlcv, _graded(ohlcv, {"a", "b", "c"}), AS_OF)
    assert _at(out, "a").fwd_rel_14 == pytest.approx(0.10)
    assert _at(out, "b").fwd_rel_14 == pytest.approx(0.0)
    assert _at(out, "c").fwd_rel_14 == pytest.approx(-0.10)


def test_ungraded_coins_do_not_move_the_median():
    ohlcv = pd.concat([_linear("a", 0.10), _linear("c", -0.10),
                       _linear("peg", 0.0), _linear("moon", 0.50)])
    out = forward_labels(ohlcv, _graded(ohlcv, {"a", "c"}), AS_OF)
    assert _at(out, "a").fwd_rel_14 == pytest.approx(0.10)
    assert _at(out, "c").fwd_rel_14 == pytest.approx(-0.10)
    assert _at(out, "moon").fwd_rel_14 == pytest.approx(0.50)


def test_no_graded_coin_with_known_return_gives_nan():
    ohlcv = pd.concat([_linear("a", 0.10), _linear("b", 0.2)])
    out = forward_labels(ohlcv, _graded(ohlcv, set()), AS_OF)
    assert out.fwd_rel_14.isna().all()


def test_forward_dip_and_vol_read_only_the_future():
    # huge fall before t must not appear; fall after t must
    closes = [100, 200, 100, 120, 60] + [60] * 20 + [66] * 20
    ohlcv = _coin("a", closes)
    out = forward_labels(ohlcv, _graded(ohlcv, {"a"}), START + pd.Timedelta(days=44))
    t = START + pd.Timedelta(days=2)  # close 100; window [t, t+14] peaks at 120 then 60
    assert _at(out, "a", t).fwd_dip_14 == pytest.approx(60 / 120 - 1)
    # rows after t: returns on days 3..16 -> log(1.2), log(.5), then zeros
    r = np.r_[np.log(1.2), np.log(0.5), np.zeros(12)]
    assert _at(out, "a", t).fwd_vol_14 == pytest.approx(np.std(r, ddof=1))


def test_horizon_past_the_data_is_unknown():
    ohlcv = pd.concat([_linear("a", 0.1, 60), _linear("b", 0.0, 60)])
    as_of = START + pd.Timedelta(days=59)
    out = forward_labels(ohlcv, _graded(ohlcv, {"a", "b"}), as_of)
    last = out[out.date > as_of - pd.Timedelta(days=28)]
    assert last.fwd_rel_28.isna().all() and last.fwd_dip_28.isna().all()
    assert last.fwd_vol_28.isna().all()
    early = out[out.date == START]
    assert early.fwd_rel_28.notna().all()


def test_coin_that_stops_early_is_unknown_not_short():
    ohlcv = pd.concat([_linear("a", 0.1), _coin("gone", [100.0] * 8), _linear("b", 0.0)])
    out = forward_labels(ohlcv, _graded(ohlcv, {"a", "b"}), AS_OF)
    row = _at(out, "gone")
    assert np.isnan(row.fwd_rel_14) and np.isnan(row.fwd_dip_14) and np.isnan(row.fwd_vol_14)


def test_end_row_within_two_days_counts():
    closes = [100.0] * 13 + [110.0] * 2 + [110.0] * 25  # day 13 = 110
    ohlcv = _coin("a", closes).drop(index=[14, 15, 16])  # last row <= day14 is day 13
    out = forward_labels(ohlcv, _graded(ohlcv, {"a"}), AS_OF)
    assert _at(out, "a").fwd_rel_14 == pytest.approx(0.0)  # alone: median is itself
    assert not np.isnan(_at(out, "a").fwd_dip_14)


def test_volatility_minimum_returns():
    closes = [100, 101, 99, 102, 100, 103, 101, 104, 102, 105, 103, 106, 104, 107, 105, 108, 106]
    ohlcv = _coin("a", closes + [106] * 20)
    out = forward_labels(ohlcv, _graded(ohlcv, {"a"}), AS_OF)
    assert not np.isnan(_at(out, "a").fwd_vol_14)
    sparse = _coin("s", closes + [106] * 20)
    sparse = sparse[sparse.index % 2 == 0]  # no exact 1-day steps: no returns
    out2 = forward_labels(sparse, _graded(sparse, {"s"}), AS_OF)
    assert out2.fwd_vol_14.isna().all()


def test_skip_day_label_starts_at_t_plus_1():
    # a: jumps 10% on day 1, then flat; b: flat. Skipping day 1 removes a's jump.
    a = np.full(40, 110.0)
    a[0] = 100.0
    ohlcv = pd.concat([_coin("a", a), _coin("b", np.full(40, 100.0)), _coin("c", np.full(40, 100.0))])
    out = skip_day_labels(ohlcv, _graded(ohlcv, {"a", "b", "c"}), AS_OF)
    assert _at(out, "a").rel_1d == pytest.approx(0.10)
    assert _at(out, "a").skip_rel_14 == pytest.approx(0.0)
    full = forward_labels(ohlcv, _graded(ohlcv, {"a", "b", "c"}), AS_OF)
    assert _at(full, "a").fwd_rel_14 == pytest.approx(0.10)


def test_skip_day_label_is_nan_without_a_t_plus_1_row():
    c = _coin("a", np.full(40, 100.0))
    ohlcv = pd.concat([c[c.date != START + pd.Timedelta(days=1)],
                       _coin("b", np.full(40, 100.0))])
    out = skip_day_labels(ohlcv, _graded(ohlcv, {"a", "b"}), AS_OF)
    row = _at(out, "a")
    assert np.isnan(row.rel_1d) and np.isnan(row.skip_rel_14) and np.isnan(row.skip_rel_28)
    assert _at(out, "b").skip_rel_14 == pytest.approx(0.0)
