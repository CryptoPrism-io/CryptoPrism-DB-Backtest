from prism.universe import is_excluded, daily_universe


def test_stablecoins_wrapped_and_tokenised_are_excluded():
    assert is_excluded("tether", "USDT")
    assert is_excluded("usd-coin", "USDC")
    assert is_excluded("wrapped-bitcoin", "WBTC")
    assert is_excluded("tesla-tokenized-stock-xstock", "TSLAX")
    assert not is_excluded("bitcoin", "BTC")
    assert not is_excluded("solana", "SOL")


def test_universe_marks_exclusions_and_drops_nonpositive_closes(ohlcv_rows):
    u = daily_universe(ohlcv_rows)
    assert set(u.columns) == {"slug", "date", "excluded"}
    assert u.query("slug == 'tether'").excluded.all()
    assert len(u.query("slug == 'bitcoin'")) == 1
