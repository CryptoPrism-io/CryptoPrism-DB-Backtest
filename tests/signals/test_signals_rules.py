from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from signals.rules import entries, regime

IDX = pd.date_range("2024-01-01", periods=3, freq="D")
SLUGS = ["aaa", "bbb", "ccc"]
T = IDX[-1]


def wide(v=np.nan, idx=IDX):
    return pd.DataFrame(v, index=idx, columns=SLUGS, dtype=float)


def make(idx=IDX):
    """Neutral features: no rule fires until a test sets the values it needs."""
    feat = {k: wide(0.0, idx) for k in ("ret5", "ret10", "ret63", "rs_btc126")}
    for k in ("ma50", "ma200", "hi55", "lo55"):
        feat[k] = wide(100.0, idx)
    feat["vol_ratio"] = wide(1.0, idx)
    feat["atr14"] = wide(5.0, idx)
    feat["dd90"] = wide(-0.5, idx)
    grades = pd.DataFrame([(s, d, 50.0) for s in SLUGS for d in idx], columns=["slug", "date", "grade"])
    inp = SimpleNamespace(
        close=wide(100.0, idx),
        universe=wide(1.0, idx).astype(bool),
        shortable=wide(1.0, idx).astype(bool),
        raw_jump=wide(0.0, idx).astype(bool),
        grades=grades,
    )
    return feat, inp


def at(df, slug="aaa"):
    return df.loc[T, slug]


def fired(df):
    return set(df.columns[df.loc[T].notna()])


def btc_feat(close, ma200, vol=0.01, p80=0.02, breadth=0.6):
    btc = pd.DataFrame({"btc_close": close, "btc_ma200": ma200, "btc_vol30": vol, "btc_vol30_p80": p80}, index=IDX[:len(close)])
    return {"btc": btc, "breadth50": pd.Series(breadth, index=btc.index)}


# regimes

def test_regime_A_bull_when_btc_above_ma200():
    r = regime(btc_feat([110.0, 90.0, np.nan], [100.0, 100.0, 100.0]), "A")
    assert r["bull"].tolist() == [True, False, False]
    assert r["slots"].tolist() == [10, 10, 0]


def test_regime_B_halves_slots_in_high_vol():
    r = regime(btc_feat([110.0, 110.0, 110.0], [100.0] * 3, vol=[0.01, 0.03, np.nan], p80=0.02), "B")
    assert r["bull"].tolist() == [True, True, False]
    assert r["slots"].tolist() == [10, 5, 0]


def test_regime_C_uses_breadth():
    r = regime(btc_feat([1.0] * 3, [2.0] * 3, breadth=[0.5, 0.49, np.nan]), "C")
    assert r["bull"].tolist() == [True, False, False]
    assert r["slots"].tolist() == [10, 10, 0]


def test_regime_rejects_unknown_kind():
    with pytest.raises(ValueError):
        regime(btc_feat([1.0], [1.0]), "Z")


# entries, one case per rule and side

def test_R_long():
    feat, inp = make()
    feat["ret10"].loc[T, "aaa"] = -0.12
    feat["ret63"].loc[T, "aaa"] = 0.1
    feat["ma200"].loc[T, "aaa"] = 90.0
    feat["ret10"].loc[T, "bbb"] = -0.12  # ret63 = 0 fails
    e = entries(feat, inp, "R", "long", None)
    assert fired(e) == {"aaa"}
    assert at(e) == pytest.approx(0.12)


def test_R_short():
    feat, inp = make()
    feat["ret10"].loc[T, "aaa"] = 0.2
    feat["ret63"].loc[T, "aaa"] = -0.1
    feat["ma200"].loc[T, "aaa"] = 110.0
    e = entries(feat, inp, "R", "short", None)
    assert fired(e) == {"aaa"}
    assert at(e) == pytest.approx(0.2)


def test_B_long_needs_quiet_atr():
    idx = pd.date_range("2023-10-04", periods=90, freq="D")
    feat, inp = make(idx)
    t = idx[-1]
    feat["hi55"].loc[t] = 99.0
    feat["vol_ratio"].loc[t] = 2.0
    feat["atr14"].loc[t] = [4.0, 6.0, 5.0]  # trailing 90-day median of atr/close stays 0.05
    e = entries(feat, inp, "B", "long", None)
    assert set(e.columns[e.loc[t].notna()]) == {"aaa", "ccc"}
    assert e.loc[t, "aaa"] == pytest.approx(2.0)


def test_B_short():
    feat, inp = make()
    feat["lo55"].loc[T, "aaa"] = 101.0
    feat["vol_ratio"].loc[T, ["aaa", "bbb"]] = [1.5, 1.4]
    feat["lo55"].loc[T, "bbb"] = 101.0
    e = entries(feat, inp, "B", "short", None)
    assert fired(e) == {"aaa"}
    assert at(e) == pytest.approx(1.5)


def test_P_long_needs_up_day_on_raw_close():
    feat, inp = make()
    feat["ret63"].loc[T] = 0.3
    feat["ma50"].loc[T] = 90.0
    feat["ret5"].loc[T] = -0.06
    inp.close.loc[T, "aaa"] = 101.0
    inp.close.loc[T, "bbb"] = 99.0
    inp.close.loc[T, "ccc"] = 100.0
    feat["ma50"].loc[T, "bbb"] = 90.0
    e = entries(feat, inp, "P", "long", None)
    assert fired(e) == {"aaa"}
    assert at(e) == pytest.approx(0.3)


def test_P_short():
    feat, inp = make()
    feat["ret63"].loc[T] = -0.3
    feat["ma50"].loc[T] = 110.0
    feat["ret5"].loc[T] = 0.06
    inp.close.loc[T, "aaa"] = 99.0
    e = entries(feat, inp, "P", "short", None)
    assert fired(e) == {"aaa"}
    assert at(e) == pytest.approx(0.3)


def big_universe(n=20):
    slugs = [f"c{i:02d}" for i in range(n)]
    feat, inp = make()
    def grow(df, fill):
        return pd.DataFrame(fill, index=IDX, columns=slugs, dtype=df.dtypes.iloc[0])
    feat = {k: grow(v, v.iloc[0, 0]) for k, v in feat.items()}
    for k in ("close", "universe", "shortable", "raw_jump"):
        v = getattr(inp, k)
        setattr(inp, k, grow(v, v.iloc[0, 0]))
    inp.grades = pd.DataFrame([(s, d, 50.0) for s in slugs for d in IDX], columns=["slug", "date", "grade"])
    feat["rs_btc126"].loc[T] = np.arange(n, dtype=float) / 10
    return feat, inp, slugs


def test_S_long_top_decile_of_universe():
    feat, inp, slugs = big_universe()
    feat["ma50"].loc[T] = 90.0
    e = entries(feat, inp, "S", "long", None)
    assert fired(e) == {"c18", "c19"}
    assert e.loc[T, "c19"] == pytest.approx(1.9)
    # c19 leaves the universe: the 90th percentile of the 19 members left is 1.62
    inp.universe.loc[T, "c19"] = False
    assert fired(entries(feat, inp, "S", "long", None)) == {"c17", "c18"}


def test_S_short_bottom_decile():
    feat, inp, slugs = big_universe()
    feat["rs_btc126"].loc[T] -= 1.0
    feat["ma50"].loc[T] = 110.0
    e = entries(feat, inp, "S", "short", None)
    assert fired(e) == {"c00", "c01"}
    assert e.loc[T, "c00"] == pytest.approx(1.0)


def test_ALL_takes_max_of_daily_ranks():
    feat, inp = make()
    # R long fires on aaa (alone, rank 1.0); P long fires on aaa and bbb
    feat["ret10"].loc[T, "aaa"] = -0.12
    feat["ret63"].loc[T, ["aaa", "bbb"]] = [0.1, 0.5]
    feat["ma200"].loc[T, "aaa"] = 90.0
    feat["ma50"].loc[T] = 90.0
    feat["ret5"].loc[T, ["aaa", "bbb"]] = -0.06
    inp.close.loc[T, ["aaa", "bbb"]] = 101.0
    feat["rs_btc126"].loc[T] = [1.0, 0.0, -1.0]  # S long fires on aaa only
    e = entries(feat, inp, "ALL", "long", None)
    assert fired(e) == {"aaa", "bbb"}
    assert at(e, "aaa") == pytest.approx(1.0)
    assert at(e, "bbb") == pytest.approx(1.0)
    assert e.loc[T].max() <= 1.0


# masks and risk filter

def short_setup():
    feat, inp = make()
    feat["lo55"].loc[T] = 101.0
    feat["vol_ratio"].loc[T] = 2.0
    return feat, inp


def test_short_signals_only_on_shortable():
    feat, inp = short_setup()
    inp.shortable.loc[T, "bbb"] = False
    assert fired(entries(feat, inp, "B", "short", None)) == {"aaa", "ccc"}


def test_signals_only_in_universe_and_not_on_raw_jump():
    feat, inp = short_setup()
    inp.universe.loc[T, "aaa"] = False
    inp.raw_jump.loc[T, "bbb"] = True
    assert fired(entries(feat, inp, "B", "short", None)) == {"ccc"}


def test_short_risk_filter_needs_drawdown_or_low_grade():
    feat, inp = short_setup()
    feat["dd90"].loc[T] = [-0.1, -0.1, -0.2]
    inp.grades.loc[(inp.grades["slug"] == "aaa") & (inp.grades["date"] == T), "grade"] = 29.0
    assert fired(entries(feat, inp, "B", "short", None)) == {"aaa", "ccc"}


def test_risk_floor_blocks_low_grade_longs():
    feat, inp = make()
    feat["ret10"].loc[T] = -0.12
    feat["ret63"].loc[T] = 0.1
    feat["ma200"].loc[T] = 90.0
    g = inp.grades
    g.loc[(g["slug"] == "aaa") & (g["date"] == T), "grade"] = 40.0
    inp.grades = g[~((g["slug"] == "ccc") & (g["date"] == T))]  # missing grade fails the floor
    assert fired(entries(feat, inp, "R", "long", None)) == {"aaa", "bbb", "ccc"}
    assert fired(entries(feat, inp, "R", "long", 50.0)) == {"bbb"}


def test_rejects_unknown_kind_and_side():
    feat, inp = make()
    with pytest.raises(ValueError):
        entries(feat, inp, "X", "long", None)
    with pytest.raises(ValueError):
        entries(feat, inp, "R", "up", None)
