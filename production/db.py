"""dbcp I/O for the daily job: OHLCV reads, the schema, and one-transaction upserts of the five tables.

Every function takes a SQLAlchemy Engine. Sessions run in UTC, so `(timestamp AT TIME ZONE 'UTC')::date`
gives the UTC day whether the column is timestamptz or naive, as prism/pull.py reads it in research.
"""
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine

from production.daily import (EQUITY_COLUMNS, MARKET_COLUMNS, PRISM_COLUMNS, TRADE_COLUMNS, WATCHLIST_COLUMNS,
                              Outputs)

log = logging.getLogger(__name__)

SCHEMA = Path(__file__).with_name("schema.sql")
OHLCV_TABLE = '"1K_coins_ohlcv"'
UTC_DAY = "(timestamp AT TIME ZONE 'UTC')::date"
UTC_SESSION = {"options": "-c timezone=UTC"}

# Write order; signals_trades is 4th. (table, Outputs field, columns, primary key, date column replaced)
TABLES = [
    ("prism_scores", "prism_scores", PRISM_COLUMNS, ("date", "slug"), "date"),
    ("signals_market", "market", MARKET_COLUMNS, ("date",), None),
    ("signals_watchlist", "watchlist", WATCHLIST_COLUMNS, ("date", "slug"), "date"),
    ("signals_trades", "trades", TRADE_COLUMNS, ("trade_id",), "entry_date"),
    ("signals_equity", "equity", EQUITY_COLUMNS, ("date",), "date"),
]
DATE_COLUMNS = {"date", "entry_date", "exit_date"}
# Tables whose whole live window is rewritten each run, so revised marks (Ruling P1) and open-trade
# marks stay exact; the others are rewritten for as_of only, so a rerun drops a coin or a watchlist
# row the first run wrote and the second did not.
LIVE_WINDOW = {"signals_trades", "signals_equity"}


def engine_from_env() -> Engine:
    """dbcp from DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME, over SSL."""
    need = ["DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME"]
    missing = [k for k in need if not os.getenv(k)]
    if missing:
        raise RuntimeError(f"missing environment variables: {missing}")
    url = URL.create("postgresql+psycopg2", username=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
                     host=os.environ["DB_HOST"], port=int(os.getenv("DB_PORT") or 5432),
                     database=os.environ["DB_NAME"])
    return create_engine(url, connect_args={"sslmode": "require", **UTC_SESSION}, pool_pre_ping=True)


def engine_from_url(url: str) -> Engine:
    return create_engine(url, connect_args=UTC_SESSION)


def apply_schema(engine: Engine) -> None:
    with engine.begin() as c:
        c.exec_driver_sql(SCHEMA.read_text())


def _utc(day) -> datetime:
    return datetime.combine(pd.Timestamp(day).date(), datetime.min.time(), tzinfo=timezone.utc)


def _days(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.normalize()


def read_first_seen(engine: Engine) -> pd.Series:
    """Each slug's first UTC date with close > 0 over its whole history."""
    sql = text(f"SELECT slug, MIN({UTC_DAY}) AS date FROM {OHLCV_TABLE} WHERE close > 0 GROUP BY slug")
    with engine.connect() as c:
        df = pd.read_sql(sql, c)
    return pd.Series(_days(df["date"]).to_numpy(), index=df["slug"].to_numpy(), name="date")


def read_ohlcv(engine: Engine, start, end) -> pd.DataFrame:
    """Rows dated start..end (UTC days, inclusive) with a daily `date` column, one row per (slug, date):
    the table has no unique key, so duplicates are dropped keeping the last, ordered as in research
    (prism/pull.py: ORDER BY slug, timestamp, id; then keep='last')."""
    sql = text(f"SELECT slug, symbol, {UTC_DAY} AS date, open, high, low, close, volume, market_cap "
               f"FROM {OHLCV_TABLE} WHERE timestamp >= :lo AND timestamp < :hi ORDER BY slug, timestamp, id")
    params = {"lo": _utc(start), "hi": _utc(pd.Timestamp(end) + pd.Timedelta(days=1))}
    with engine.connect() as c:
        df = pd.read_sql(sql, c, params=params)
    df["date"] = _days(df["date"])
    for col in ("open", "high", "low", "close", "volume", "market_cap"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)
    return df.drop_duplicates(["slug", "date"], keep="last").reset_index(drop=True)


def _value(v, date_col: bool):
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if date_col:
        return pd.Timestamp(v).date()
    return v.item() if isinstance(v, np.generic) else v


def _records(df: pd.DataFrame, columns) -> list[dict]:
    return [{c: _value(v, c in DATE_COLUMNS) for c, v in zip(columns, row)}
            for row in df[columns].itertuples(index=False, name=None)]


def _upsert_sql(table: str, columns, pk) -> str:
    cols = ", ".join(columns)
    vals = ", ".join(f":{c}" for c in columns)
    sets = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c not in pk)
    return f"INSERT INTO {table} ({cols}) VALUES ({vals}) ON CONFLICT ({', '.join(pk)}) DO UPDATE SET {sets}"


def _log_revisions(c, equity: pd.DataFrame, live_start) -> None:
    old = pd.read_sql(text("SELECT date, equity FROM signals_equity WHERE date >= :d"), c,
                      params={"d": pd.Timestamp(live_start).date()})
    if old.empty:
        return
    old = old.set_index(_days(old["date"]))["equity"]
    new = equity.set_index(_days(equity["date"]))["equity"]
    both = old.index.intersection(new.index)
    moved = both[(old[both] - new[both]).abs() > 1e-9]
    if len(moved):
        log.warning("revised equity on %d earlier dates (P1 cleaned prices), first %s: %.6f -> %.6f",
                    len(moved), moved[0].date(), old[moved[0]], new[moved[0]])


def upsert(engine: Engine, outputs: Outputs, live_start=None) -> dict[str, int]:
    """Write the five tables in one transaction: all or nothing. as_of is the market row's date;
    live_start defaults to the first equity date (the simulator starts the book on it)."""
    as_of = pd.Timestamp(outputs.market["date"].iloc[0]).date()
    if live_start is None:
        live_start = outputs.equity["date"].min()
    live_start = pd.Timestamp(live_start).date()
    counts = {}
    with engine.begin() as c:
        _log_revisions(c, outputs.equity, live_start)
        for table, field, columns, pk, date_col in TABLES:
            df = getattr(outputs, field)
            if date_col is not None:
                if table in LIVE_WINDOW:
                    c.execute(text(f"DELETE FROM {table} WHERE {date_col} >= :d"), {"d": live_start})
                else:
                    c.execute(text(f"DELETE FROM {table} WHERE {date_col} = :d"), {"d": as_of})
            rows = _records(df, columns)
            if rows:
                c.execute(text(_upsert_sql(table, columns, pk)), rows)
            counts[table] = len(rows)
    log.info("wrote %s", ", ".join(f"{t}={n}" for t, n in counts.items()))
    return counts


def utc_today():
    return datetime.now(timezone.utc).date()

