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
    assert set(u.columns) == {"slug", "date", "excluded", "asset_class", "price_stale"}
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


# ---- pegged-asset contract (3 Dec 2026) ----
import numpy as np
import pandas as pd
from prism.universe import daily_universe as _du


def _series(slug, symbol, closes, start="2024-01-01"):
    d = pd.date_range(start, periods=len(closes))
    return pd.DataFrame({"slug": slug, "symbol": symbol, "date": d, "close": closes})


def _wavy(n, seed, vol=0.03, base=100.0):
    r = np.random.default_rng(seed).normal(0, vol, n)
    return base * np.exp(np.cumsum(r))


def test_contract_missed_slugs_are_excluded():
    for slug, sym in [("fidelity-digital-dollar", "FIDD"), ("liquity-v2", "BOLD"), ("solstice-usx", "USX"),
                      ("tether-usat", "USAT"), ("solstice-eusx", "EUSX"), ("xsgd", "XSGD"),
                      ("frankencoin", "ZCHF"), ("kgst", "KGST"), ("tether-gold", "XAUT"), ("pax-gold", "PAXG")]:
        assert is_excluded(slug, sym), slug
    assert not is_excluded("bitcoin", "BTC")


def test_tokenised_uranium_is_a_commodity():
    # Found ranking near the top on 2026-12-01 after the pegged-asset sweep.
    assert is_excluded("xu3o8", "XU3O8")


def test_fiat_codes_match_whole_tokens_or_short_affixes_only():
    assert is_excluded("x1", "USDT") and is_excluded("x2", "EURC") and is_excluded("x3", "TGBP")
    assert not is_excluded("neuralai", "NEURAL")
    assert not is_excluded("some-neural", "NEURAL")  # not in the allow-list, still not a fiat code
    assert not is_excluded("audius", "AUDIO")


def test_giggle_fund_and_neural_stay_in_the_universe():
    rows = pd.concat([_series("neuralai", "NEURAL", _wavy(60, 1)), _series("giggle-fund", "GIGGLE", _wavy(60, 2))])
    u = _du(rows)
    assert not u.excluded.any() and (u.asset_class == "crypto").all()


def test_behaviour_only_usd_peg_is_caught():
    rows = _series("mystery-coin", "MYST", 1 + np.random.default_rng(3).normal(0, 0.004, 120))
    u = _du(rows)
    last = u.iloc[-1]
    assert last.asset_class == "stablecoin" and last.excluded
    assert not u.iloc[:20].excluded.any()  # fewer than 30 rows of history: not yet decided


def test_behaviour_only_non_usd_fiat_peg_is_caught():
    rows = _series("mystery-sgd", "MSGD", 0.74 + np.random.default_rng(4).normal(0, 0.002, 120))
    assert _du(rows).iloc[-1].excluded


def test_stale_series_is_caught_and_not_a_peg():
    rows = _series("frozen", "FRZ", np.full(60, 0.37))
    last = _du(rows).iloc[-1]
    assert last.price_stale and last.excluded and last.asset_class == "crypto"


def test_volatile_coin_is_not_stale_or_pegged():
    last = _du(_series("wild", "WLD", _wavy(120, 5))).iloc[-1]
    assert not last.excluded and not last.price_stale and last.asset_class == "crypto"


def test_point_in_time_a_later_peg_is_not_excluded_earlier():
    closes = np.concatenate([_wavy(150, 6, base=50.0), np.full(200, 1.0) + np.random.default_rng(7).normal(0, 0.002, 200)])
    u = _du(_series("depegged-later", "DPL", closes))
    assert not u.iloc[:150].excluded.any()
    assert u.iloc[-1].excluded
    # same prefix, truncated: identical flags (no look-ahead)
    u2 = _du(_series("depegged-later", "DPL", closes[:150]))
    assert (u2.excluded.to_numpy() == u.iloc[:150].excluded.to_numpy()).all()


def test_gold_named_slug_needs_low_volatility():
    assert _du(_series("some-gold-miner", "SGM", _wavy(80, 8))).iloc[-1].asset_class == "crypto"
    calm = _series("gold-backed-x", "GBX", 2300 * np.exp(np.cumsum(np.random.default_rng(9).normal(0, 0.003, 80))))
    assert _du(calm).iloc[-1].asset_class == "commodity"


# ---- leak fix (5 Dec 2026, portfolio run 1) ----
def test_pre_ipo_and_stock_tokens_are_tokenized():
    from prism.universe import name_class
    assert is_excluded("openai-pre-ipo-stock-republic", "OPENAI")
    assert name_class("openai-pre-ipo-stock-republic", "preOPAI") == "tokenized_asset"
    assert name_class("spacex-pre-ipo-stock-republic", "preSPCX") == "tokenized_asset"
    assert name_class("some-company-stock", "SCS") == "tokenized_asset"
    assert name_class("acme-pre-ipo", "ACME") == "tokenized_asset"
    # real coins that match by name only stay in
    for slug, sym in [("giggle-fund", "GIGGLE"), ("4stock", "4Stock"), ("gstock", "GSTOCK"), ("neuralai", "NEURAL")]:
        assert not is_excluded(slug, sym), slug
    assert not is_excluded("bitcoin", "BTC")


def test_comtech_gold_is_a_commodity():
    from prism.universe import name_class
    for slug, sym in [("comtech-gold", "CGO"), ("vnx-gold", "VNXAU"), ("gold-kau", "KAU"), ("goldgr", "GOLDGR")]:
        assert name_class(slug, sym) == "commodity", slug
    # caught on every day, even when its price is too noisy for the gold behaviour check
    noisy = _series("comtech-gold", "CGO", _wavy(120, 10, vol=0.02, base=115.0))
    u = _du(noisy)
    assert (u.asset_class == "commodity").all() and u.excluded.all()
    # gold-named crypto stays crypto
    assert not is_excluded("bitcoin-gold", "BTG")
    assert not is_excluded("adventure-gold", "AGLD")
