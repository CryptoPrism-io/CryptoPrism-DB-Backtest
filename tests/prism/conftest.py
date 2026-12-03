import pandas as pd
import pytest


@pytest.fixture
def ohlcv_rows():
    # Hand-written rows for tests only: btc and usdt on 2 days, one btc close = 0.
    return pd.DataFrame(
        {
            "slug": ["bitcoin", "bitcoin", "tether", "tether"],
            "symbol": ["BTC", "BTC", "USDT", "USDT"],
            "date": pd.to_datetime(["2024-01-01", "2024-01-02"] * 2),
            "close": [100.0, 0.0, 1.0, 1.0],
        }
    )
