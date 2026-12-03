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


def test_missing_symbol_or_slug_does_not_raise():
    assert not is_excluded("bitcoin", float("nan"))
    assert not is_excluded("bitcoin", None)
    assert not is_excluded(float("nan"), "BTC")
    assert not is_excluded(None, None)
    assert is_excluded("tether", float("nan"))
    assert is_excluded(float("nan"), "USDT")


def test_xstock_tokenised_and_liquid_staking_are_excluded():
    assert is_excluded("tesla-xstock", "TSLAX")
    assert is_excluded("something-tokenised-fund", "STF")
    assert is_excluded("rocket-pool-eth", "RETH")
    assert is_excluded("jito-staked-sol", "JITOSOL")
    assert is_excluded("wrapped-solana", "SOL")
