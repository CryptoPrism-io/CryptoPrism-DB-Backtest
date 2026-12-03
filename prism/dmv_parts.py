"""DMV parts per (slug, date), read from the point-in-time DMV table.

Column selection and renaming only. Values are unchanged and NaN stays NaN.
The source is already restricted to complete rows, so nothing is filled here.
"""
import pandas as pd

RENAMES = {
    "durability_score": "durability",
    "momentum_score": "momentum",
    "valuation_score": "risk_adjusted_return",
}


def dmv_parts(pit: pd.DataFrame) -> pd.DataFrame:
    return pit[["slug", "date", *RENAMES]].rename(columns=RENAMES)
