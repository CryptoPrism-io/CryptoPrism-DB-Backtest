import pandas as pd

from prism.grade import PART_NAMES
from prism.research import bad_slug_count, coverage_by_year


def test_bad_slug_count_finds_nan_and_literal_strings():
    df = pd.DataFrame({"slug": ["bitcoin", "NA", "null", None, "ok"]})
    assert bad_slug_count({"x": df})["x"] == 3


def test_coverage_counts_only_graded_rows():
    rows = []
    for slug, excluded in [("a", False), ("b", True), ("c", False)]:
        r = {"slug": slug, "date": pd.Timestamp("2020-01-01"), "excluded": excluded,
             "crash": slug == "a", "death_180": False, "left_list_180": False}
        r.update({p: 50.0 for p in PART_NAMES})
        rows.append(r)
    panel = pd.DataFrame(rows)
    panel.loc[panel["slug"] == "c", ["Durability", "Drawdown"]] = float("nan")  # core rule fails
    cov = coverage_by_year(panel)
    assert cov["coins"].loc[2020, "graded_coins"] == 1
    assert cov["label_shares"].loc[2020, "crash"] == 1.0


def test_wins_since_uses_only_later_years_and_its_own_threshold():
    rows = []
    for year in (2018, 2019, 2020):
        rows.append({"method": "M0", "year": year, "auc_crash": .5, "auc_death": .5, "median_daily_rank_change": 6.0})
        better = .4 if year == 2018 else .6
        rows.append({"method": "M1", "year": year, "auc_crash": better, "auc_death": better, "median_daily_rank_change": 3.0})
    from prism.research import wins_since
    r = wins_since(pd.DataFrame(rows), "M1", 2019, 2)
    assert r["years_beaten_crash"] == 2 and r["wins"]
    assert not wins_since(pd.DataFrame(rows), "M1", 2018, 3)["wins"]


def test_graded_mask_is_the_shared_gradability_rule():
    from prism.grade import gradable
    from prism.research import graded_mask
    rows = []
    for slug, thin, new in [("a", False, False), ("b", True, False), ("c", False, True)]:
        r = {"slug": slug, "date": pd.Timestamp("2020-01-01"), "excluded": False,
             "too_thin": thin, "too_new": new}
        r.update({p: 50.0 for p in PART_NAMES})
        rows.append(r)
    panel = pd.DataFrame(rows)
    assert graded_mask(panel).tolist() == [True, False, False]
    assert graded_mask(panel).equals(gradable(panel))
