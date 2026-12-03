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
    "rocket-pool-eth", "coinbase-wrapped-staked-eth", "mantle-staked-ether",
    "jito-staked-sol", "marinade-staked-sol", "lido-staked-sol",
    "wrapped-solana", "wrapped-bnb", "wrapped-avax",
}
WRAPPED_SYMBOLS = {
    "WBTC", "WETH", "STETH", "WSTETH", "WEETH", "CBBTC", "WBETH",
    "RETH", "CBETH", "METH", "JITOSOL", "MSOL", "WSOL", "WBNB", "WAVAX",
}

_STABLE_SYMBOLS = {"DAI", "FRAX", "BUSD", "GUSD", "LUSD", "MIM"}

# Real coins that an RWA substring rule (id or symbol) catches by name only. Each entry needs a reason.
NOT_RWA_IDS = {
    "giggle-fund",  # GIGGLE: a traded token (median volume ~$20M), not a fund; matched "-fund" by name only
    # AI-themed tokens whose symbols contain "EUR" (NEUR-al); none is a euro coin.
    "neuralai",  # NEURAL
    "neur-sh",   # NEUR
    "neurahub",  # NEURA
}


def _text(value) -> str:
    """Return value as a string; None, NaN and other non-strings become ''."""
    return value if isinstance(value, str) else ""


def _is_stablecoin(slug: str, symbol: str) -> bool:
    if slug in STABLECOIN_IDS:
        return True
    s = _text(symbol).upper()
    return "USD" in s or s in _STABLE_SYMBOLS


def _is_rwa(slug: str, symbol: str) -> bool:
    if slug in RWA_IDS:
        return True
    i = _text(slug).lower()
    if i in NOT_RWA_IDS:
        return False
    # "tokenised" and "xstock" are additions, not in the TS file.
    if any(k in i for k in ("tokenized", "tokenised", "xstock", "-fund", "swap-fund", "heloc", "treasury")):
        return True
    return "EUR" in _text(symbol).upper()


def _is_wrapped(slug: str, symbol: str) -> bool:
    return slug in WRAPPED_IDS or _text(symbol).upper() in WRAPPED_SYMBOLS


def is_excluded(slug: str, symbol: str) -> bool:
    return _is_stablecoin(slug, symbol) or _is_rwa(slug, symbol) or _is_wrapped(slug, symbol)


def slug_symbols(rows: pd.DataFrame) -> pd.Series:
    """Each slug's most frequent symbol; a tie goes to the alphabetically first symbol."""
    counts = rows.groupby(["slug", "symbol"], dropna=False).size().rename("n").reset_index()
    counts = counts.sort_values(["slug", "n", "symbol"], ascending=[True, False, True], na_position="last")
    return counts.drop_duplicates("slug").set_index("slug")["symbol"]


def daily_universe(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """One row per (slug, date) with close > 0, flagged `excluded`.

    `excluded` is decided once per slug, from its most frequent symbol, so it does not
    depend on row order. `ohlcv` needs columns slug, symbol, date, close.
    """
    rows = ohlcv.loc[ohlcv["close"] > 0, ["slug", "symbol", "date"]].drop_duplicates(["slug", "date"])
    symbols = slug_symbols(rows)
    per_slug = pd.Series([is_excluded(s, y) for s, y in symbols.items()], index=symbols.index, dtype=bool)
    out = rows[["slug", "date"]].copy()
    out["excluded"] = out["slug"].map(per_slug).astype(bool)
    return out.reset_index(drop=True)
