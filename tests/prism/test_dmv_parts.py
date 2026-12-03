import numpy as np
import pandas as pd
import pytest

from prism.dmv_parts import dmv_parts


@pytest.fixture
def pit_rows():
    # Hand-written PIT DMV rows for tests only. Values are on the -100..100 scale.
    return pd.DataFrame(
        {
            "slug": ["bitcoin", "bitcoin", "tether"],
            "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-01"]),
            "durability_score": [10.0, -20.5, 55.0],
            "momentum_score": [30.0, 0.0, -40.0],
            "valuation_score": [-5.0, 60.0, 12.5],
            "d_pct_var": [0.1, 0.2, 0.3],
            "d_pct_cvar": [0.4, 0.5, 0.6],
            "v_met_ath": [1.0, 2.0, 3.0],
            "v_met_atl": [4.0, 5.0, 6.0],
            "d_met_ath_days": [1, 2, 3],
            "d_met_atl_days": [4, 5, 6],
            "d_met_coin_age_d": [100, 101, 102],
            "incomplete": [False, False, False],
        }
    )


@pytest.fixture
def pit_rows_with_null_momentum(pit_rows):
    rows = pit_rows.copy()
    rows["momentum_score"] = rows["momentum_score"].astype("float64")
    rows.loc[0, "momentum_score"] = np.nan
    rows.loc[0, "incomplete"] = True
    return rows


def test_valuation_is_renamed_not_changed(pit_rows):
    out = dmv_parts(pit_rows)
    assert "valuation_score" not in out.columns
    assert (out.risk_adjusted_return == pit_rows.valuation_score).all()


def test_null_stays_null(pit_rows_with_null_momentum):
    assert dmv_parts(pit_rows_with_null_momentum).momentum.isna().iloc[0]
