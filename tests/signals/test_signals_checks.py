import re
import sys

import numpy as np
import pandas as pd
import pytest

import signals.checks as ck
from signals.checks import Setting, best_year, cut, frozen_for, grid_configs
from signals.sim import Config

REAL = ck.Path("data/prism")


def test_grid_configs_follow_the_setting():
    assert len(grid_configs(Setting("b", "b"))) == 90
    k4 = grid_configs(Setting("k", "k", k=4.0))
    assert len(k4) == 30 and {c.k for c in k4} == {4.0} and {c.book for c in k4} == {"long"}
    assert {c.risk_floor for c in grid_configs(Setting("f", "f", floor="none"))} == {None}
    base = Config("A", "B", 3.0, 50.0, "long")
    assert frozen_for(Setting("f", "f", floor="none"), base).name == "A-B-k3-fnone-L"
    assert frozen_for(Setting("k", "k", k=2.0), base).name == "A-B-k2-f50-L"
    assert frozen_for(Setting("c", "c", cost=0.004), base) == base


def test_leave_out_drops_the_best_year():
    idx = pd.date_range("2018-01-01", "2025-11-30")
    rng = np.random.default_rng(0)
    ret = pd.Series(rng.normal(0, 0.01, len(idx)), idx)
    ret[ret.index.year == 2021] += 0.01
    eq = pd.DataFrame({"ret": ret, "turnover": 0.0})
    assert best_year(eq) == 2021
    assert 2021 not in set(cut(eq, 2021).index.year) and len(cut(eq)) == len(idx)


@pytest.mark.skipif(not REAL.exists(), reason="sealed data not present")
def test_checks_run_sealed(tmp_path, monkeypatch):
    calls = []
    real_load = ck.load

    def spy(*a, **k):
        assert not a, "load must be called by keyword"
        calls.append(k.get("unseal", False))
        return real_load(**k)

    monkeypatch.setattr(ck, "load", spy)
    monkeypatch.setattr(ck, "grid_configs", lambda st: [Config("A", "B", st.k or 3.0, 50.0, "long"),
                                                        Config("B", "B", st.k or 3.0, None, "long")])
    settings = [Setting("base", "as tested"), Setting("cost2", "costs doubled", cost=0.004),
                Setting("leave_out", "without the best year", leave_out=True)]
    out = ck.main(tmp_path, settings=settings, seeds=range(2), fill_seeds=range(2), workers=1)
    assert calls and not any(calls)
    for f in ("checks.md", "checks.json"):
        text = (tmp_path / f).read_text()
        dates = pd.to_datetime(pd.Series(re.findall(r"\d{4}-\d{2}-\d{2}", text)), errors="coerce")
        assert (dates.dropna() <= ck.SEAL_DATE).all(), f
    assert len(out["results"]) == 6 and len(out["entries"]) == 3
    assert (tmp_path / "checks.md").read_text().startswith("# Trading signals research: robustness checks")


def test_research_cli_has_checks_flag(monkeypatch, tmp_path):
    got = {}
    monkeypatch.setattr(ck, "main", lambda out, workers=None: got.update(out=out))
    monkeypatch.setattr(sys, "argv", ["research", "--checks", "--out", str(tmp_path)])
    import runpy
    runpy.run_module("signals.research", run_name="__main__")
    assert got["out"] == tmp_path
