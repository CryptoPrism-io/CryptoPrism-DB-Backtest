"""dbcp I/O for the daily job: OHLCV reads, the schema, and one-transaction upserts of the job's tables.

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

from production.daily import (DMV_COLUMNS, EQUITY_COLUMNS, MARKET_COLUMNS, PRISM_COLUMNS, PRISM_MARKET_COLUMNS,
                              TRADE_COLUMNS, WATCHLIST_COLUMNS, Outputs)
from production.state import State, resolve_live_start

log = logging.getLogger(__name__)

SCHEMA = Path(__file__).with_name("schema.sql")
OHLCV_TABLE = '"1K_coins_ohlcv"'
UTC_DAY = "(timestamp AT TIME ZONE 'UTC')::date"
UTC_SESSION = {"options": "-c timezone=UTC"}
# The weekly loop's sessions: Postgres itself refuses any write in them.
READ_ONLY_SESSION = {"options": "-c timezone=UTC -c default_transaction_read_only=on"}

# Write order; signals_trades is 4th. (table, Outputs field, columns, primary key, date column replaced)
TABLES = [
    ("prism_scores", "prism_scores", PRISM_COLUMNS, ("date", "slug"), "date"),
    ("signals_market", "market", MARKET_COLUMNS, ("date",), None),
    ("signals_watchlist", "watchlist", WATCHLIST_COLUMNS, ("date", "slug"), "date"),
    ("signals_trades", "trades", TRADE_COLUMNS, ("trade_id",), "entry_date"),
    ("signals_equity", "equity", EQUITY_COLUMNS, ("date",), "date"),
    ("prism_market", "prism_market", PRISM_MARKET_COLUMNS, ("date",), "date"),
    ("dmv_reads", "dmv_reads", DMV_COLUMNS, ("date", "slug"), "date"),
]
DATE_COLUMNS = {"date", "entry_date", "exit_date"}
# Tables whose whole live window is rewritten each run, so revised marks (Ruling P1) and open-trade
# marks stay exact; the others are rewritten for as_of only, so a rerun drops a coin or a watchlist
# row the first run wrote and the second did not.
LIVE_WINDOW = {"signals_trades", "signals_equity"}


def engine_from_env(read_only: bool = False) -> Engine:
    """dbcp from DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME, over SSL. read_only: every
    transaction is read-only (default_transaction_read_only), so Postgres rejects writes."""
    need = ["DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME"]
    missing = [k for k in need if not os.getenv(k)]
    if missing:
        raise RuntimeError(f"missing environment variables: {missing}")
    url = URL.create("postgresql+psycopg2", username=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
                     host=os.environ["DB_HOST"], port=int(os.getenv("DB_PORT") or 5432),
                     database=os.environ["DB_NAME"])
    session = READ_ONLY_SESSION if read_only else UTC_SESSION
    return create_engine(url, connect_args={"sslmode": "require", "connect_timeout": 30, **session},
                         pool_pre_ping=True, executemany_mode="values_plus_batch")


def engine_from_url(url: str, read_only: bool = False) -> Engine:
    return create_engine(url, connect_args=READ_ONLY_SESSION if read_only else UTC_SESSION)


def apply_schema(engine: Engine) -> None:
    with engine.begin() as c:
        c.exec_driver_sql(SCHEMA.read_text())


def _utc(day) -> datetime:
    return datetime.combine(pd.Timestamp(day).date(), datetime.min.time(), tzinfo=timezone.utc)


def _days(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.normalize()


def read_state(conn) -> State:
    """The record's state; tables that do not exist yet count as empty."""
    exists = conn.execute(text(
        "SELECT to_regclass('signals_meta') IS NOT NULL, to_regclass('signals_equity') IS NOT NULL, "
        "to_regclass('signals_market') IS NOT NULL")).one()
    live = has_equity = last = None
    if exists[0]:
        v = conn.execute(text("SELECT value FROM signals_meta WHERE key = 'live_start'")).scalar()
        live = pd.Timestamp(v) if v else None
    if exists[1]:
        has_equity = conn.execute(text("SELECT EXISTS (SELECT 1 FROM signals_equity)")).scalar()
    if exists[2]:
        last = conn.execute(text("SELECT MAX(date) FROM signals_market")).scalar()
    return State(live, bool(has_equity), pd.Timestamp(last) if last is not None else None)


def read_record_state(engine: Engine) -> State:
    with engine.connect() as c:
        return read_state(c)


def read_first_seen(engine: Engine) -> pd.Series:
    """Each slug's first UTC date with close > 0 over its whole history."""
    sql = text(f"SELECT slug, MIN({UTC_DAY}) AS date FROM {OHLCV_TABLE} WHERE close > 0 GROUP BY slug")
    with engine.connect() as c:
        df = pd.read_sql(sql, c)
    return pd.Series(_days(df["date"]).to_numpy(), index=df["slug"].to_numpy(), name="date")


def day_is_done(engine: Engine, last_written) -> bool:
    """Whether every table already holds the newest OHLCV day, so a scheduled run has nothing to add."""
    if last_written is None:
        return False
    with engine.connect() as c:
        newest = c.execute(text(
            f"SELECT {UTC_DAY} FROM {OHLCV_TABLE} ORDER BY timestamp DESC LIMIT 1")).scalar()
        if newest is None or pd.Timestamp(newest) != pd.Timestamp(last_written):
            return False
        return bool(c.execute(text(
            "SELECT EXISTS (SELECT 1 FROM prism_market WHERE date = :d) "
            "AND EXISTS (SELECT 1 FROM dmv_reads WHERE date = :d)"), {"d": newest}).scalar())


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
    """Write the TABLES, and on the first run signals_meta's live_start, in one transaction: all or
    nothing. A None table (a failed extra, Outputs.failed_extras) is skipped: no delete, no insert; an empty
    frame still replaces the day's rows. as_of is the market row's date; live_start defaults to the first equity date (the simulator
    starts the book on it). The state rules (production.state) are checked again inside the transaction
    and raise StateError before anything is written."""
    as_of = pd.Timestamp(outputs.market["date"].iloc[0]).date()
    if live_start is None:
        live_start = outputs.equity["date"].min()
    live_start = pd.Timestamp(live_start).date()
    counts = {}
    with engine.begin() as c:
        c.execute(text("LOCK TABLE signals_meta IN EXCLUSIVE MODE"))
        _, first_run = resolve_live_start(read_state(c), live_start, as_of)
        if first_run:
            c.execute(text("INSERT INTO signals_meta (key, value, updated_at) VALUES ('live_start', :v, now())"),
                      {"v": live_start.isoformat()})
            log.info("first run: stored live_start %s", live_start)
        _log_revisions(c, outputs.equity, live_start)
        for table, field, columns, pk, date_col in TABLES:
            df = getattr(outputs, field)
            if df is None:  # an extra that failed this run: keep what an earlier run of the day wrote
                log.error("%s not computed this run: left untouched", table)
                continue
            if date_col is not None:
                if table in LIVE_WINDOW:
                    c.execute(text(f"DELETE FROM {table} WHERE {date_col} >= :d AND {date_col} <= :a"),
                              {"d": live_start, "a": as_of})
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

