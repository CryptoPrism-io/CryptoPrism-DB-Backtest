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
