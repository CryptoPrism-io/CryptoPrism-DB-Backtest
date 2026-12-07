-- Signals, Prism and DMV-read tables in cp_backtest. Idempotent and additive: safe to run before every write.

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

-- Added 2026-12-07 (additive only).
-- The catalog check comes first, so the steady state takes no lock on the live table; the one real ALTER
-- gives up after 10 s instead of queueing every reader behind it.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
                   WHERE table_schema = current_schema() AND table_name = 'prism_scores'
                     AND column_name = 'why') THEN
        SET LOCAL lock_timeout = '10s';
        ALTER TABLE prism_scores ADD COLUMN why text;
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS prism_market (
    date         date             PRIMARY KEY,
    n_graded     integer          NOT NULL,
    crash_share  double precision,
    median_grade double precision
);

CREATE TABLE IF NOT EXISTS dmv_reads (
    date            date             NOT NULL,
    slug            text             NOT NULL,
    trend           double precision,
    trend_quality   double precision,
    risk_adj_return double precision,
    direction       text,
    PRIMARY KEY (date, slug)
);
