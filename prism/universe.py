"""Daily universe: which (slug, date) rows are gradable, and which are excluded.

Exclusion lists are ported verbatim from
cryptoprism-app-revamp/src/lib/config/stablecoins.ts (STABLECOIN_IDS, RWA_IDS,
isStablecoin, isExcludedAsset), read 2026-12-03.
WRAPPED_IDS / WRAPPED_SYMBOLS are NOT in that file; added here 2026-12-03
because wrapped and liquid-staked assets just track their base asset.
"""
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
}
WRAPPED_SYMBOLS = {"WBTC", "WETH", "STETH", "WSTETH", "WEETH", "CBBTC", "WBETH"}

_STABLE_SYMBOLS = {"DAI", "FRAX", "BUSD", "GUSD", "LUSD", "MIM"}


def _is_stablecoin(slug: str, symbol: str) -> bool:
    if slug in STABLECOIN_IDS:
        return True
    s = (symbol or "").upper()
    return "USD" in s or s in _STABLE_SYMBOLS


def _is_rwa(slug: str, symbol: str) -> bool:
    if slug in RWA_IDS:
        return True
    i = (slug or "").lower()
    if any(k in i for k in ("tokenized", "-fund", "swap-fund", "heloc", "treasury")):
        return True
    return "EUR" in (symbol or "").upper()


def _is_wrapped(slug: str, symbol: str) -> bool:
    return slug in WRAPPED_IDS or (symbol or "").upper() in WRAPPED_SYMBOLS


def is_excluded(slug: str, symbol: str) -> bool:
    return _is_stablecoin(slug, symbol) or _is_rwa(slug, symbol) or _is_wrapped(slug, symbol)


def daily_universe(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """One row per (slug, date) with close > 0, flagged `excluded`.

    `ohlcv` needs columns slug, symbol, date, close.
    """
    rows = ohlcv.loc[ohlcv["close"] > 0, ["slug", "symbol", "date"]].drop_duplicates(["slug", "date"])
    excluded = [is_excluded(s, y) for s, y in zip(rows["slug"], rows["symbol"])]
    out = rows[["slug", "date"]].copy()
    out["excluded"] = pd.Series(excluded, index=out.index, dtype=bool)
    return out.reset_index(drop=True)
