import numpy as np
import pandas as pd
import pytest

import signals.data as sd
from signals.data import SEAL_DATE, assert_sealed, build_full, load, seal


def _ohlcv(slug, dates, close, volume=1e6):
    close = np.asarray(close, dtype=float)
    return pd.DataFrame({"slug": slug, "symbol": slug.upper(), "date": dates, "open": close, "high": close * 1.1,
                         "low": close * 0.9, "close": close, "volume": volume, "market_cap": close * 1e6})


def _grades(slugs, dates):
    return pd.DataFrame([(s, d, 50.0) for s in slugs for d in dates], columns=["slug", "date", "grade"])


@pytest.fixture
def sources(tmp_path, monkeypatch):
    """Tiny ohlcv files and grades spanning the seal; the panel file is a stand-in for daily_grades."""
    dates = pd.date_range("2025-10-21", "2025-12-20")
    data_dir = tmp_path / "prism"
    data_dir.mkdir()
    spiky = np.linspace(1, 2, len(dates))
    # spike on the last two sealed days that reverts only after the seal
    spiky[dates.get_indexer([pd.Timestamp("2025-11-29"), SEAL_DATE])] *= 50
    ohlcv = pd.concat([_ohlcv("aa", dates, np.linspace(1, 2, len(dates))), _ohlcv("bb", dates, spiky)])
    ohlcv.to_parquet(data_dir / "ohlcv_2025.parquet")
    panel = tmp_path / "panel.parquet"
    pd.DataFrame({"x": [1]}).to_parquet(panel)
    monkeypatch.setattr(sd, "daily_grades", lambda _panel: _grades(["aa", "bb"], dates))
    return {"panel_path": panel, "data_dir": data_dir, "cache_dir": tmp_path / "cache",
            "log_path": tmp_path / "reports" / "signals" / "unseal.log"}


def test_sealed_load_ends_at_seal_date(sources):
    full = load(unseal=True, **sources)  # first call writes the full cache
    assert full.close.index.max() > SEAL_DATE
    sealed = load(**sources)  # second call reads that cache and must still seal it
    for name in ("open", "high", "low", "close", "volume", "open_c", "close_c",
                 "raw_jump", "universe", "shortable"):
        assert getattr(sealed, name).index.max() == SEAL_DATE
    assert sealed.grades["date"].max() == SEAL_DATE
    assert (sd.CACHE_DIR != sources["cache_dir"]) and pd.read_parquet(
        sources["cache_dir"] / "close.parquet").index.max() > SEAL_DATE


def test_sealed_load_after_unsealed_is_unchanged(sources):
    before = load(**sources)
    unsealed = load(unseal=True, **sources)
    after = load(**sources)
    assert after.close_c.index.max() == SEAL_DATE
    for name in ("open_c", "high_c", "low_c", "close_c"):
        pd.testing.assert_frame_equal(getattr(before, name), getattr(after, name), check_freq=False)
    # the sealed load cannot see the revert, so it keeps the spike; the unsealed load cleans it
    assert after.close_c.loc[SEAL_DATE, "bb"] == after.close.loc[SEAL_DATE, "bb"]
    assert unsealed.close_c.loc[SEAL_DATE, "bb"] < unsealed.close.loc[SEAL_DATE, "bb"] / 10


def test_reading_past_seal_raises_without_unseal():
    idx = pd.date_range("2025-11-28", periods=3)
    assert_sealed(pd.DataFrame({"a": [1, 2, 3]}, index=idx))
    with pytest.raises(ValueError):
        assert_sealed(pd.DataFrame({"a": [1, 2, 3, 4]}, index=pd.date_range(idx[0], periods=4)))
    with pytest.raises(ValueError):
        assert_sealed(pd.DataFrame({"date": [pd.Timestamp("2025-12-01")], "grade": [1.0]}))


def test_unseal_writes_log(sources):
    load(**sources)
    assert not sources["log_path"].exists()
    load(unseal=True, **sources)
    load(unseal=True, **sources)
    lines = sources["log_path"].read_text().splitlines()
    assert len(lines) == 2
    utc, sha, caller = lines[0].split("\t")
    assert pd.Timestamp(utc).tzinfo is not None
    assert len(sha) == 40 or sha == "unknown"
    assert "test_signals_data.py" in caller and "test_unseal_writes_log" in caller


def _universe_full(n_coins, days=40, graded=None):
    dates = pd.date_range("2024-01-01", periods=days)
    slugs = [f"c{i:03d}" for i in range(n_coins)]
    # volume is already USD; coin i trades i+1 dollars a day, so higher index ranks higher
    ohlcv = pd.concat([_ohlcv(s, dates, [1.0] * days, volume=float(i + 1)) for i, s in enumerate(slugs)])
    grades = _grades(graded if graded is not None else slugs, dates)
    return dates, slugs, build_full(ohlcv, grades)


def test_universe_is_top100_by_30d_median_dollar_volume_among_graded():
    dates, slugs, full = _universe_full(130, graded=None)
    univ = full["universe"]
    assert not univ.iloc[: sd.DV_MIN_ROWS - 1].any().any()  # under 20 rows there is no median
    day = univ.loc[dates[-1]]
    assert day.sum() == 100
    assert set(day[day].index) == set(slugs[30:])

    # an ungraded coin is never in the universe, even with the most volume
    dates, slugs, full = _universe_full(130, graded=[f"c{i:03d}" for i in range(129)])
    assert "c129" not in full["universe"].columns or not full["universe"]["c129"].any()
    day = full["universe"].loc[dates[-1]]
    assert set(day[day].index) == set(slugs[29:129])

    # ties go to the alphabetically first slug
    d = pd.date_range("2024-01-01", periods=30)
    ohlcv = pd.concat([_ohlcv(f"t{i:03d}", d, [1.0] * 30, volume=5.0) for i in range(101)][::-1])
    univ = build_full(ohlcv, _grades([f"t{i:03d}" for i in range(101)], d))["universe"]
    assert univ.loc[d[-1]].sum() == 100 and not univ.loc[d[-1], "t100"]

    # the median uses data <= t only: a later volume surge does not change earlier days
    dates = pd.date_range("2024-01-01", periods=40)
    vols = {f"c{i:03d}": np.full(40, float(i + 1)) for i in range(101)}
    vols["c000"][20:] = 1e9
    ohlcv = pd.concat([_ohlcv(s, dates, [1.0] * 40, volume=v) for s, v in vols.items()])
    univ = build_full(ohlcv, _grades(list(vols), dates))["universe"]
    assert not univ.loc[dates[24], "c000"] and univ.loc[dates[-1], "c000"]


def test_shortable_needs_365_days_history():
    dates = pd.date_range("2023-01-01", "2024-03-01")
    old = _ohlcv("old", dates, [1.0] * len(dates))
    new_dates = dates[dates >= "2023-06-01"]
    new = _ohlcv("new", new_dates, [1.0] * len(new_dates))
    full = build_full(pd.concat([old, new]), _grades(["old", "new"], dates[dates >= "2023-07-01"]))
    assert full["universe"].loc["2023-07-15", ["old", "new"]].all()
    assert not full["shortable"].loc["2023-12-31"].any()
    assert full["shortable"].loc["2024-01-01", "old"] and not full["shortable"].loc["2024-01-01", "new"]
    assert not full["shortable"].loc["2024-03-01", "new"]
    assert full["shortable"].loc["2024-03-01", "old"]
    assert (full["shortable"] <= full["universe"]).all().all()


def test_bad_price_day_cleaned_across_ohlc():
    dates = pd.date_range("2024-01-01", periods=30)
    close = [1.0] * 30
    close[25] = 50.0  # reverting spike
    close[10] = -1.0  # non-positive print
    a = _ohlcv("a", dates, close)
    a.loc[a["date"] == dates[25], ["open", "high", "low"]] = [40.0, 60.0, 30.0]
    inputs = seal(build_full(a, _grades(["a"], dates)), None)
    day = dates[25]
    assert inputs.close.loc[day, "a"] == 50.0 and inputs.high.loc[day, "a"] == 60.0  # raw untouched
    for col in ("open_c", "high_c", "low_c", "close_c"):
        assert getattr(inputs, col).loc[day, "a"] == 1.0
    assert inputs.high_c.loc[dates[24], "a"] == pytest.approx(1.1)  # good days keep their bar
    assert np.isnan(inputs.close.loc[dates[10], "a"]) and np.isnan(inputs.close_c.loc[dates[10], "a"])
    assert inputs.raw_jump.loc[day, "a"] and inputs.raw_jump.loc[dates[26], "a"]
    assert inputs.raw_jump["a"].sum() == 2


def _good_close_bar(day, **ohl):
    dates = pd.date_range("2024-01-01", periods=30)
    a = _ohlcv("a", dates, [1.0] * 30)
    for col, v in ohl.items():
        a.loc[a["date"] == dates[day], col] = v
    return dates, seal(build_full(a, _grades(["a"], dates)), None)


def test_bad_high_on_good_close_day_is_clipped():
    dates, inputs = _good_close_bar(25, high=40.0)
    d = dates[25]
    assert inputs.high.loc[d, "a"] == 40.0
    assert inputs.high_c.loc[d, "a"] == 1.0 and inputs.low_c.loc[d, "a"] == 1.0
    assert inputs.close_c.loc[d, "a"] == 1.0
    assert inputs.high_c.loc[dates[24], "a"] == pytest.approx(1.1)


def test_bad_low_on_good_close_day_is_clipped():
    dates, inputs = _good_close_bar(25, low=0.01, open=1.05)
    d = dates[25]
    assert inputs.low_c.loc[d, "a"] == 1.0 and inputs.high_c.loc[d, "a"] == 1.05
    assert inputs.open_c.loc[d, "a"] == 1.05


def test_bad_open_on_good_close_day_becomes_close():
    dates, inputs = _good_close_bar(25, open=0.05)
    d = dates[25]
    assert inputs.open_c.loc[d, "a"] == 1.0
    assert inputs.low_c.loc[d, "a"] == pytest.approx(0.9)  # high and low were in range, so kept
    assert inputs.high_c.loc[d, "a"] == pytest.approx(1.1)


def test_top_n_has_its_own_cache_and_default_is_unchanged(sources):
    default = load(**sources)
    one = load(top_n=1, **sources)
    assert sources["cache_dir"].exists() and sd.cache_dir_for(sources["cache_dir"], 1).exists()
    assert sd.cache_dir_for(sources["cache_dir"], sd.TOP_N) == sources["cache_dir"]
    assert one.universe.sum(axis=1).max() == 1 and default.universe.sum(axis=1).max() == 2
    pd.testing.assert_frame_equal(load(**sources).universe, default.universe, check_freq=False)
