"""SQL builders (plain SELECTs, run read-only on the VM) and the CSV -> Parquet loader."""
from pathlib import Path

import pandas as pd

PIT_SCHEMA = "pit_dmv_cp011_v2_20260812_1315"
DATE_COLUMNS = ("date", "score_date")
TEXT_COLUMNS = ("slug", "symbol")  # read as written: a slug "NA" or "null" is a name, not a gap
# pandas' default NA strings, applied to every column except TEXT_COLUMNS.
NA_STRINGS = ["", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND",
              "1.#QNAN", "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a", "nan", "null"]


def _year_bounds(year: int) -> tuple[str, str]:
    return f"{year}-01-01", f"{year + 1}-01-01"


def ohlcv_sql(year: int) -> str:
    lo, hi = _year_bounds(year)
    return (
        "SELECT slug, symbol, (timestamp AT TIME ZONE 'UTC')::date AS date, "
        "open, high, low, close, volume, market_cap "
        'FROM "1K_coins_ohlcv" '
        f"WHERE (timestamp AT TIME ZONE 'UTC')::date >= '{lo}' "
        f"AND (timestamp AT TIME ZONE 'UTC')::date < '{hi}' "
        "ORDER BY slug, timestamp, id"
    )


def pit_dmv_sql(year: int) -> str:
    # The table already uses the plan's names; it has no bin columns, so every raw feature is kept.
    lo, hi = _year_bounds(year)
    return (
        "SELECT slug, date, durability_score, momentum_score, valuation_score, "
        "d_pct_var, d_pct_cvar, v_met_ath, v_met_atl, d_met_ath_days, d_met_atl_days, "
        "d_met_coin_age_d, incomplete "
        f"FROM {PIT_SCHEMA}.dmv_rows "
        f"WHERE date >= '{lo}' AND date < '{hi}' "
        "ORDER BY slug, date, methodology_version"
    )


def news_sql() -> str:
    return (
        "SELECT slug, (timestamp AT TIME ZONE 'UTC')::date AS date, "
        "news_sentiment_1d, news_sentiment_3d, news_sentiment_7d, news_volume_zscore_1d "
        'FROM "FE_NEWS_SIGNALS" ORDER BY slug, date, timestamp, id'
    )


def onchain_sql() -> str:
    return (
        "SELECT token_id, score_date, chain, overall, network_activity, whale_behavior, "
        "holder_conviction, usage_growth FROM onchain_scores ORDER BY token_id, score_date, id"
    )


def load_csv_to_parquet(csv_path: Path, parquet_path: Path, key: list[str], stamp: str | None = None) -> int:
    """Write the CSV as Parquet with one row per key; the last row of a key wins. Returns duplicates dropped.

    "Last" is by the `stamp` column when given (then input order does not matter), otherwise by input
    order (a stable sort on the key), so the SQL must order ties itself. The stamp column is kept.
    """
    header = pd.read_csv(csv_path, nrows=0).columns
    df = pd.read_csv(csv_path, parse_dates=[c for c in DATE_COLUMNS if c in header], keep_default_na=False,
                     na_values={c: NA_STRINGS for c in header if c not in TEXT_COLUMNS})
    before = len(df)
    df = df.sort_values(key + ([stamp] if stamp else []), kind="stable")
    df = df.drop_duplicates(subset=key, keep="last").reset_index(drop=True)
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(parquet_path, index=False)
    return before - len(df)


if __name__ == "__main__":
    import sys

    kind, *args = sys.argv[1:]
    if kind in ("ohlcv", "pit_dmv"):
        print((ohlcv_sql if kind == "ohlcv" else pit_dmv_sql)(int(args[0])))
    elif kind == "news":
        print(news_sql())
    elif kind == "onchain":
        print(onchain_sql())
    elif kind == "load":
        csv, parquet, *key = args
        print(load_csv_to_parquet(Path(csv), Path(parquet), key))
    else:
        raise SystemExit(f"unknown kind: {kind}")
