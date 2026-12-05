"""Daily universe: which (slug, date) rows are gradable, and which are excluded.

Ported from the pegged-asset contract (3 Dec 2026, cryptoprism-api asset_class module), so
research, API and app agree on what is not graded. Sources of the lists:
- cryptoprism-app-revamp/src/lib/config/stablecoins.ts (STABLECOIN_IDS, RWA_IDS);
- cryptoprism-api/src/services/exclusions.py (API_STABLE_IDS, API_WRAPPED_IDS, tokenised pattern);
- WRAPPED_IDS / WRAPPED_SYMBOLS: research package, wrapped and liquid-staked assets track their base asset;
- CONTRACT_*: coins the 90-day sweep to 1 Dec 2026 found missing everywhere.

asset_class is crypto | stablecoin | commodity | wrapped | tokenized_asset. A row is `excluded` when
its class is not crypto, or its price is stale. Name rules use each slug's most frequent symbol;
the behaviour rules use only the 90 days up to each date (point in time).
"""
import re

import numpy as np
import pandas as pd

STABLECOIN_IDS = {
    "tether", "usd-coin", "dai", "first-digital-usd", "usds", "ethena-usde",
    "usdd", "paypal-usd", "true-usd", "frax", "gemini-dollar", "binance-usd",
    "pax-dollar", "liquity-usd", "susds", "ethena-staked-usde", "usd1-wlfi",
    "usdt0", "global-dollar", "falcon-finance-usdf", "ondo-us-dollar-yield",
    "blackrock-usd-institutional-digital-liquidity-fund",
}

RWA_IDS = {
    "hashnote-usyc", "united-stables", "blockchain-capital", "gho",
    "spiko-amundi-overnight-swap-fund-eur", "figure-heloc", "eutbl", "ylds",
    "usx", "stable-2",
}

WRAPPED_IDS = {
    "wrapped-bitcoin", "weth", "staked-ether", "wrapped-steth",
    "wrapped-eeth", "coinbase-wrapped-btc", "wrapped-beacon-eth",
    "rocket-pool-eth", "coinbase-wrapped-staked-eth", "mantle-staked-ether",
    "jito-staked-sol", "marinade-staked-sol", "lido-staked-sol",
    "wrapped-solana", "wrapped-bnb", "wrapped-avax",
}
WRAPPED_SYMBOLS = {
    "WBTC", "WETH", "STETH", "WSTETH", "WEETH", "CBBTC", "WBETH",
    "RETH", "CBETH", "METH", "JITOSOL", "MSOL", "WSOL", "WBNB", "WAVAX",
}

API_STABLE_IDS = {
    'aegis-yusd', 'allunity-eur', 'anchored-coins-aeur', 'asusdf', 'binance-staked-sol',
    'binance-usd', 'blackrock-usd-institutional-digital-liquidity-fund', 'cbeth', 'celo-dollar',
    'celo-euro', 'crvusd', 'dai', 'decentralized-euro', 'electronic-usd', 'elixir-deusd',
    'ethena-labs-usdtb', 'ethena-staked-usde', 'ethena-usde', 'ether-fi-staked-eth',
    'eur-coinvertible', 'eurite', 'euro-coin', 'falcon-finance-usdf', 'fei-usd',
    'fidelity-digital-dollar', 'figure-heloc', 'first-digital-usd',
    'franklin-onchain-u-s-government-money-fund', 'frax-usd', 'freedom-dollar', 'gemini-dollar',
    'gho', 'global-dollar', 'global-dollar-usdg', 'gusd', 'hashnote-usyc', 'hi-dollar',
    'hyperliquid-usd', 'jito-staked-sol', 'kelp-dao-restaked-eth', 'lido-staked-ether',
    'lift-dollar', 'liquity-usd', 'lisusd', 'lusd', 'mantle-staked-ether',
    'marinade-staked-sol', 'metamask-usd', 'multi-collateral-dai', 'neutrino-usd',
    'noble-dollar', 'ondo-us-dollar-yield', 'openeden-open-dollar', 'origin-dollar',
    'pax-dollar', 'paxos-standard', 'paypal-usd', 'prisma-mkusd', 'quantoz-eurq',
    'quantoz-usdq', 'renzo-restaked-eth', 'reth', 'ripple-usd', 'rocket-pool-eth',
    'smardex-usdn', 'sperax-usd', 'stablr-euro', 'stablr-usd', 'staked-ether',
    'stakewise-staked-ether', 'standx-dusd', 'stasis-euro', 'stasis-eurs', 'steth',
    'straitsx-xusd', 'susd', 'susds', 'terrausd', 'tether', 'tether-eurt', 'true-usd',
    'trueusd', 'united-stables', 'usd-ai', 'usd-coin', 'usd-coinvertible', 'usd1', 'usd1-wlfi',
    'usdai', 'usdb', 'usdd', 'usdf', 'usdgo', 'usdj', 'usdk', 'usdm', 'usds', 'usdsui', 'usdt0',
    'usdtb', 'usdx-kava', 'usual-usd', 'venus-busd', 'verified-usd', 'vnx-euro', 'weeth',
    'worldwide-usd', 'zusd',
}

API_WRAPPED_IDS = {
    'binance-bridged-usdt-bnb-smart-chain', 'bridged-usdc-polygon-pos-bridge',
    'coinbase-wrapped-btc', 'coinbase-wrapped-staked-eth', 'renbtc', 'tbtc',
    'usd-coin-wormhole-from-ethereum', 'wbtc', 'weth', 'wrapped-avax', 'wrapped-beacon-eth',
    'wrapped-bitcoin', 'wrapped-bnb', 'wrapped-eeth', 'wrapped-ether', 'wrapped-matic',
    'wrapped-ncg', 'wrapped-onus', 'wrapped-solana', 'wrapped-steth', 'wrapped-tezos',
    'wrapped-tron',
}

# Contract additions (sweep to 2026-12-01). Class by id.
CONTRACT_STABLE_IDS = {
    "fidelity-digital-dollar", "liquity-v2", "solstice-usx", "tether-usat", "solstice-eusx",
    "xsgd", "frankencoin", "kgst",
}
CONTRACT_COMMODITY_IDS = {"tether-gold", "pax-gold", "xu3o8"}  # xu3o8: tokenised uranium, added 2026-12-04
# Gold tokens priced at one gram of gold (~$108-136, same as matrixdock-gold / 31.1), added 2026-12-05.
# By id, not by a looser gold behaviour check: Comtech Gold's 90-day daily std reaches 0.023, above
# Bitcoin Gold's calmest 90 days (0.0226), so no single threshold separates them on every day.
CONTRACT_COMMODITY_IDS |= {"comtech-gold", "vnx-gold", "gold-kau", "goldgr"}

_STABLE_SYMBOLS = {"DAI", "FRAX", "BUSD", "GUSD", "LUSD", "MIM"}
FIAT_CODES = ("USD", "EUR", "GBP", "CHF", "SGD", "JPY", "AUD", "CAD", "KGS")
# Real coins that a name rule catches by name only. Each entry needs a reason.
ALLOW_CRYPTO_IDS = {
    "giggle-fund",  # GIGGLE: a traded token (median volume ~$20M), not a fund; matched "-fund" by name only
    # AI-themed tokens whose symbols contain "EUR" (NEUR-al); none is a euro coin.
    "neuralai",  # NEURAL
    "neur-sh",   # NEUR
    "neurahub",  # NEURA
    # Meme tokens priced ~$0.01 with 250-390% yearly vol and $7-16M daily volume; matched "stock" by name only.
    "4stock",  # 4Stock
    "gstock",  # GSTOCK
}
_TOKENIZED_RE = re.compile(r"tokeni[sz]ed|stock|pre-?ipo|-ondo|treasury|-fund|heloc", re.IGNORECASE)

PEG_BAND, PEG_SHARE, PEG_MIN_ROWS, BEHAVIOUR_WINDOW = 0.03, 0.90, 30, "90D"
FIAT_PEG_STD = 0.006
STALE_STD, STALE_WINDOW, STALE_MIN_ROWS = 0.0005, 30, 20

_FIAT_RE = {
    # Whole token, or the code with a short affix: USDT, EURC, TGBP, XSGD, FDUSD, USD1, USDT0.
    # Never inside an unrelated word (NEURAL, AUDIO).
    c: re.compile(rf"^(?:[A-Z]{{0,3}}USD[A-Z0-9]?[A-Z0-9]?|[A-Z]?{c}[A-Z]?[0-9]?)$" if c == "USD"
                  else rf"^[A-Z]?{c}[A-Z]?[0-9]?$")
    for c in FIAT_CODES
}


def _text(value) -> str:
    """Return value as a string; None, NaN and other non-strings become ''."""
    return value if isinstance(value, str) else ""


def _has_fiat_code(symbol: str) -> bool:
    s = _text(symbol).upper()
    tokens = [t for t in re.split(r"[^A-Z0-9]+", s) if t] or [s]
    return any(rx.match(t) for t in tokens for rx in _FIAT_RE.values())


def name_class(slug: str, symbol: str) -> str:
    """Asset class from lists and name/symbol rules only (contract rules 1-3)."""
    i = _text(slug).lower()
    if i in ALLOW_CRYPTO_IDS:
        return "crypto"
    s = _text(symbol).upper()
    if i in CONTRACT_COMMODITY_IDS or s in {"XAUT", "PAXG"} or re.match(r"^XAU", s):
        return "commodity"
    if i in STABLECOIN_IDS or i in API_STABLE_IDS or i in CONTRACT_STABLE_IDS:
        return "stablecoin"
    if i in RWA_IDS or _TOKENIZED_RE.search(i):
        return "tokenized_asset"
    if i in WRAPPED_IDS or i in API_WRAPPED_IDS or s in WRAPPED_SYMBOLS:
        return "wrapped"
    if s in _STABLE_SYMBOLS or _has_fiat_code(s):
        return "stablecoin"
    return "crypto"


def is_excluded(slug: str, symbol: str) -> bool:
    """Name-rule exclusion only (no price data): True when the class is not crypto."""
    return name_class(slug, symbol) != "crypto"


def slug_symbols(rows: pd.DataFrame) -> pd.Series:
    """Each slug's most frequent symbol; a tie goes to the alphabetically first symbol."""
    counts = rows.groupby(["slug", "symbol"], dropna=False).size().rename("n").reset_index()
    counts = counts.sort_values(["slug", "n", "symbol"], ascending=[True, False, True], na_position="last")
    return counts.drop_duplicates("slug").set_index("slug")["symbol"]


def _behaviour(rows: pd.DataFrame) -> pd.DataFrame:
    """Per-row point-in-time flags. `rows` has slug, date, close > 0, sorted by slug, date.

    usd_peg / fiat_peg use the 90 calendar days up to and including each date; price_stale uses
    the last 30 rows. Every window looks backwards only.
    """
    df = rows.copy()
    df["log_ret"] = np.log(df["close"]).groupby(df["slug"]).diff()
    df["near_one"] = ((df["close"] - 1.0).abs() <= PEG_BAND).astype(float)
    g = df.set_index("date").groupby("slug")
    roll = lambda col: g[col].rolling(BEHAVIOUR_WINDOW)
    df["w_n"] = roll("near_one").count().to_numpy()
    df["w_share"] = roll("near_one").mean().to_numpy()
    df["w_std"] = roll("log_ret").std().to_numpy()
    df["w_close_med"] = roll("close").median().to_numpy()
    df["price_stale"] = (
        df.groupby("slug")["log_ret"].rolling(STALE_WINDOW, min_periods=STALE_MIN_ROWS).std()
        .reset_index(level=0, drop=True).sort_index() < STALE_STD
    ).fillna(False)
    enough = df["w_n"] >= PEG_MIN_ROWS
    df["usd_peg"] = enough & (df["w_share"] >= PEG_SHARE)
    df["fiat_peg"] = (enough & ~df["usd_peg"] & (df["w_std"] < FIAT_PEG_STD)
                      & ((df["w_close_med"] - 1.0).abs() > PEG_BAND) & ~df["price_stale"])
    df["low_vol"] = enough & (df["w_std"] < FIAT_PEG_STD)
    return df[["usd_peg", "fiat_peg", "low_vol", "price_stale"]]


def daily_universe(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """One row per (slug, date) with close > 0: `asset_class`, `price_stale`, `excluded`.

    Name rules are decided once per slug from its most frequent symbol, so they do not depend on
    row order. Behaviour rules (USD peg, fiat peg, stale price, gold by name) are point in time.
    `excluded` = asset_class != crypto or price_stale. `ohlcv` needs columns slug, symbol, date, close.
    """
    rows = (ohlcv.loc[ohlcv["close"] > 0, ["slug", "symbol", "date", "close"]]
            .drop_duplicates(["slug", "date"]).sort_values(["slug", "date"]).reset_index(drop=True))
    symbols = slug_symbols(rows)
    static = pd.Series([name_class(s, y) for s, y in symbols.items()], index=symbols.index)
    out = rows[["slug", "date"]].copy()
    cls = out["slug"].map(static).astype(object)
    beh = _behaviour(rows)
    gold = out["slug"].astype(str).str.contains("gold", case=False) & beh["low_vol"]
    crypto = cls == "crypto"
    cls = cls.mask(crypto & gold, "commodity")
    cls = cls.mask(crypto & ~gold & (beh["usd_peg"] | beh["fiat_peg"]), "stablecoin")
    out["asset_class"] = cls
    # Stale is evaluated only for crypto, as in the contract.
    out["price_stale"] = beh["price_stale"].astype(bool) & (cls == "crypto")
    out["excluded"] = (out["asset_class"] != "crypto") | out["price_stale"]
    return out.reset_index(drop=True)
