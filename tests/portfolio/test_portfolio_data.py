import pandas as pd

from portfolio.data import daily_grades, wide

PARTS = ["Durability", "Momentum", "Drawdown", "Tail risk", "Volatility", "Liquidity",
         "Risk-adjusted return", "On-chain health", "News tone"]


def _panel():
    rows = []
    for slug, excluded, base in [("a", False, 20.0), ("b", False, 80.0), ("peg", True, 50.0)]:
        r = {"slug": slug, "date": pd.Timestamp("2026-01-01"), "excluded": excluded,
             "too_thin": False, "too_new": False}
        r.update({p: base for p in PARTS})
        rows.append(r)
    return pd.DataFrame(rows)


def test_daily_grades_keeps_only_graded():
    g = daily_grades(_panel())
    assert set(g["slug"]) == {"a", "b"}
    assert g["grade"].between(0, 100).all()
    assert list(g.columns) == ["slug", "date", "grade"]


def test_wide_has_every_calendar_day_and_nan_gaps():
    d = pd.to_datetime
    o = pd.DataFrame({"slug": ["a", "a", "a", "b", "b"],
                      "date": d(["2026-01-01", "2026-01-03", "2026-01-03", "2026-01-01", "2026-01-02"]),
                      "close": [1.0, 2.0, 3.0, 10.0, 11.0]})
    w = wide(o, "close")
    assert len(w) == 3 and w.index.is_monotonic_increasing
    assert pd.isna(w.loc["2026-01-02", "a"]) and pd.isna(w.loc["2026-01-03", "b"])
    assert w.loc["2026-01-03", "a"] == 3.0
