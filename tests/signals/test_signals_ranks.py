from types import SimpleNamespace

import numpy as np
import pandas as pd

from signals import research
from signals.ranks import BACK, rescore
from signals.sim import Config

IDX = pd.date_range("2024-01-01", periods=60, freq="D")
SLUGS = ["aaa", "bbb", "ccc"]


def _w(v):
    return pd.DataFrame(v, index=IDX, columns=SLUGS, dtype=float)


def _market():
    close = _w(100.0)
    volume = _w(1e6)
    volume.iloc[-5:, 1] = 5e6  # bbb: a fresh USD volume surge
    close.iloc[:, 2] = 1000.0  # ccc: a high price must not raise its volume score
    grades = _w(50.0).assign(aaa=90.0).stack().rename("grade").rename_axis(["date", "slug"]).reset_index()
    inp = SimpleNamespace(close=close, volume=volume, grades=grades)
    feat = {"rs_btc126": _w(0.0).assign(ccc=0.5), "hi55": _w(90.0), "atr14": _w(5.0)}
    return inp, feat


def test_rescore_keeps_the_fired_coins_and_reorders_them():
    inp, feat = _market()
    strength = _w(np.nan)
    strength.iloc[-1] = [3.0, 2.0, 1.0]
    strength.iloc[-2, 0] = 1.0
    for rank, top in (("rs126", "ccc"), ("grade", "aaa"), ("volsurge", "bbb")):
        s = rescore(feat, inp, strength, rank)
        pd.testing.assert_frame_equal(s.notna(), strength.notna())
        assert s.iloc[-1].idxmax() == top, rank


def test_unscored_fired_coin_stays_at_the_back():
    inp, feat = _market()
    feat["rs_btc126"].iloc[-1, 0] = np.nan
    strength = _w(np.nan)
    strength.iloc[-1] = 1.0
    s = rescore(feat, inp, strength, "rs126")
    assert s.iloc[-1, 0] == BACK and s.iloc[-1].notna().all()


def test_combo_is_the_mean_within_day_rank():
    inp, feat = _market()
    strength = _w(np.nan)
    strength.iloc[-1] = 1.0
    s = rescore(feat, inp, strength, "combo")
    # rs: ccc first; breakout ATRs tie; volume surge: bbb first
    assert s.iloc[-1]["aaa"] < min(s.iloc[-1]["bbb"], s.iloc[-1]["ccc"])


def test_rank_round_trips_through_the_grid_and_leaves_live_names_alone():
    live = Config("A", "B", 3.0, 50.0, "long")
    assert live.name == "A-B-k3-f50-L" and "rank" not in research._cfg_cols(live)
    c = Config("A", "B", 3.0, 50.0, "long", "combo")
    assert c.name == "A-B-k3-f50-L-rcombo"
    assert research.config_of(pd.Series(research._cfg_cols(c))) == c
    assert research.config_of(pd.Series({**research._cfg_cols(live), "rank": np.nan})) == live
