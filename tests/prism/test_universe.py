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


def test_exclusion_is_one_value_per_slug_from_its_most_frequent_symbol():
    import pandas as pd
    rows = pd.DataFrame({
        "slug": ["coin"] * 3,
        "symbol": ["ABC", "USDX", "ABC"],  # USDX would exclude; ABC is the usual symbol
        "date": pd.to_datetime(["2024-01-01", "2024-01-02", "2024-01-03"]),
        "close": 1.0,
    })
    for frame in (rows, rows.iloc[::-1]):
        u = daily_universe(frame)
        assert not u.excluded.any() and len(u) == 3


def test_symbol_tie_is_broken_deterministically():
    import pandas as pd
    rows = pd.DataFrame({"slug": ["coin"] * 2, "symbol": ["ZZZ", "USDX"],
                         "date": pd.to_datetime(["2024-01-01", "2024-01-02"]), "close": 1.0})
    a, b = daily_universe(rows), daily_universe(rows.iloc[::-1])
    assert a.excluded.tolist() == b.excluded.tolist()


def test_giggle_fund_is_a_real_coin_but_other_funds_stay_excluded():
    assert not is_excluded("giggle-fund", "GIGGLE")
    assert is_excluded("some-money-market-fund", "SMMF")


def test_neural_named_tokens_are_not_euro_coins_but_euro_coins_stay_excluded():
    # "EUR" inside NEURAL / NEUR / NEURA is a substring match, not a euro peg
    assert not is_excluded("neuralai", "NEURAL")
    assert not is_excluded("neur-sh", "NEUR")
    assert not is_excluded("neurahub", "NEURA")
    assert is_excluded("euro-coin", "EURC")
