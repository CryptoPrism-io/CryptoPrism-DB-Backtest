-- Signals tables in dbcp. Idempotent: safe to run before every write.

CREATE TABLE IF NOT EXISTS prism_scores (
    date        date             NOT NULL,
    slug        text             NOT NULL,
    grade       double precision,
    status      text             NOT NULL,
    liquidity   double precision,
    volatility  double precision,
    drawdown    double precision,
    tail_risk   double precision,
    PRIMARY KEY (date, slug)
);

CREATE TABLE IF NOT EXISTS signals_market (
    date          date             PRIMARY KEY,
    mode          text             NOT NULL,
    window_open   boolean          NOT NULL,
    n_breakouts   integer          NOT NULL,
    btc_close     double precision NOT NULL,
    btc_ma200     double precision NOT NULL,
    rules_version text             NOT NULL,
    stale_held    text             NOT NULL DEFAULT '',
    coverage      double precision
);

CREATE TABLE IF NOT EXISTS signals_watchlist (
    date       date             NOT NULL,
    slug       text             NOT NULL,
    symbol     text,
    strength   double precision,
    ref_price  double precision,
    atr14      double precision,
    stop       double precision,
    trail_rule text,
    size_pct   double precision,
    grade      double precision,
    label      text,
    PRIMARY KEY (date, slug)
);

CREATE TABLE IF NOT EXISTS signals_trades (
    trade_id   text             PRIMARY KEY,
    slug       text             NOT NULL,
    entry_date date             NOT NULL,
    entry_px   double precision,
    stop0      double precision,
    exit_date  date,
    exit_px    double precision,
    reason     text,
    r_multiple double precision,
    pnl        double precision,
    status     text             NOT NULL
);

CREATE TABLE IF NOT EXISTS signals_equity (
    date        date             PRIMARY KEY,
    equity      double precision NOT NULL,
    btc_equity  double precision,
    drawdown    double precision,
    open_trades integer          NOT NULL
);

CREATE TABLE IF NOT EXISTS signals_meta (
    key        text        PRIMARY KEY,
    value      text,
    updated_at timestamptz NOT NULL DEFAULT now()
);
