"""The daily computation, pure (no database): OHLCV in, the signals, Prism and DMV-read tables out.

compute() runs the code the research tested: prism (universe, price parts, ranks, grade with the
30/50/10/10 weights), signals.data.inputs_from_ohlcv, signals.features, signals.rules and
signals.sim.simulate with the frozen config from reports/signals/research/frozen_rules.json.

Prism grades here use OHLCV only. The research panel also merged DMV, on-chain and news parts, but
they carry weight 0, and gradability does not need them: the core rule is
(Durability or Drawdown) and Liquidity and (Volatility or Tail risk), and Drawdown (from the 30- and
180-day drawdowns) is present on every rankable row, so Durability never decides it. The one input
that needs more than the window is history_days (R21: graded from day 30). It must count from each
coin's first row ever, not from the window's first row, so callers pass `first_seen`. With it the
grades equal daily_grades(panel_fixed_0.5) on every day of 2025 (tests/production).

Point in time: rows after as_of are dropped first. The frame starts at live_start - HISTORY_DAYS,
a fixed start for the life of the launch, so ATR seeding and price cleaning do not move from one
run to the next.

Prism extras: `prism_scores.why` (why_text: the two highest part ranks and the lowest, one template) and a
`prism_market` row per day (n_graded, crash_share from prism.grade.market_health on the raw-close
drawdown_90, median grade).

DMV reads (`dmv_reads`) call the trend research functions through one adapter, dmv_reads():
window_features on the last TREND_LOOKBACK_DAYS of the frame (enough for its 14- and 90-day calendar
windows, so the as_of values equal those from any longer history), graded_for_trend with the day's Prism
ranks standing in for the research panel and first_seen standing in for the full OHLCV history, reads()
with the stored long_share, and direction() with the stored strong cuts (reports/trend/choices.json, read
at run time, never refit). The production ranks carry no DMV pillars, so reads()' old-DMV baseline
columns come out NaN; they are not written.
"""
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.data import W, daily_grades
from prism.features import price_parts
from prism.grade import grade, market_health, part_ranks
from prism.universe import daily_universe
from signals.data import build_full, check_usd_volume, inputs_from_ohlcv
from signals.features import BTC, features
from signals.page import LABEL
from signals.rules import entries, regime
from signals.sim import MAX_NOTIONAL, RISK, TARGET_R, TIME_STOP_DAYS, Config, simulate
from trend.direction import direction
from trend.features import WINDOWS, window_features
from trend.reads import graded_for_trend, reads

FROZEN_RULES = Path("reports/signals/research/frozen_rules.json")
TREND_CHOICES = Path("reports/trend/choices.json")
TREND_LOOKBACK_DAYS = max(WINDOWS.values())  # a 90-day window ending on as_of plus the return into its first day
LONG_SHARE = 0.5  # the blend the 30/50/10/10 weights were chosen on (panel_*_0.5)
HISTORY_DAYS = 420
FUNDING, COST = 0.10, 0.002
DELIST_GRACE_DAYS = 7
MIN_COINS = 500
START_EQUITY = 100.0
MAX_LAG_DAYS = 2
MIN_COVERAGE = 0.95  # Ruling S4: a day needs 95% of the previous day's coins

log = logging.getLogger(__name__)

PRISM_COLUMNS = ["date", "slug", "grade", "status", "liquidity", "volatility", "drawdown", "tail_risk", "why"]
PRISM_MARKET_COLUMNS = ["date", "n_graded", "crash_share", "median_grade"]
DMV_COLUMNS = ["date", "slug", "trend", "trend_quality", "risk_adj_return", "direction"]
MARKET_COLUMNS = ["date", "mode", "window_open", "n_breakouts", "btc_close", "btc_ma200", "rules_version",
                  "stale_held", "coverage"]
WATCHLIST_COLUMNS = ["date", "slug", "symbol", "strength", "ref_price", "atr14", "stop", "trail_rule",
                     "size_pct", "grade", "label"]
TRADE_COLUMNS = ["trade_id", "slug", "entry_date", "entry_px", "stop0", "exit_date", "exit_px", "reason",
                 "r_multiple", "pnl", "status"]
EQUITY_COLUMNS = ["date", "equity", "btc_equity", "drawdown", "open_trades"]
PART_COLUMNS = {"Liquidity": "liquidity", "Volatility": "volatility", "Drawdown": "drawdown",
                "Tail risk": "tail_risk"}
# (high, low) per part. Every part rank is higher = healthier, so the high phrase is the good one.
WHY_PHRASES = {
    "Liquidity": ("deep liquidity", "thin trading"),
    "Volatility": ("calm prices", "large swings"),
    "Drawdown": ("small drawdowns", "deep drawdowns"),
    "Tail risk": ("mild crash days", "heavy crash days"),
}
WEAK_BELOW = 50.0  # a part rank below this may be called weak; at or above it, strong (Ruling W1)


EXTRAS = ("prism_market", "dmv_reads")


class StaleData(Exception):
    """The OHLCV is late or partial: the job must write nothing."""


@dataclass
class Outputs:
    prism_scores: pd.DataFrame
    market: pd.DataFrame
    watchlist: pd.DataFrame
    trades: pd.DataFrame
    equity: pd.DataFrame
    # The extras. None means "failed this run": the writer leaves the table untouched (see compute()).
    prism_market: pd.DataFrame | None = field(default_factory=lambda: pd.DataFrame(columns=PRISM_MARKET_COLUMNS))
    dmv_reads: pd.DataFrame | None = field(default_factory=lambda: pd.DataFrame(columns=DMV_COLUMNS))

    @property
    def failed_extras(self) -> list[str]:
        return [name for name in EXTRAS if getattr(self, name) is None]


@dataclass(frozen=True)
class TrendChoices:
    long_share: float
    strong: tuple[float, float, float, float]  # (up_ret, up_slope, down_ret, down_slope), trend.direction's order


def load_trend_choices(path: Path = TREND_CHOICES) -> TrendChoices:
    ch = json.loads(Path(path).read_text())
    s = ch["strong"]
    return TrendChoices(float(ch["long_share"]), (float(s["up_return_cut"]), float(s["up_slope_cut"]),
                                                  float(s["down_return_cut"]), float(s["down_slope_cut"])))


def load_rules(path: Path = FROZEN_RULES) -> Config:
    fr = json.loads(Path(path).read_text())
    cfg = Config(fr["regime"], fr["entry"], float(fr["k"]), fr["risk_floor"], fr["book"])
    if cfg.name != fr["config"]:
        raise ValueError(f"{path}: fields give {cfg.name}, file says {fr['config']}")
    return cfg


def normalize(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """dbcp rows carry `timestamp`; the research code reads a tz-naive daily `date`."""
    if "date" in ohlcv:
        return ohlcv
    return ohlcv.assign(date=utc_days(ohlcv["timestamp"])).drop(columns="timestamp")


def utc_days(values) -> pd.Series:
    """Tz-naive UTC midnight: tz-aware values are converted to UTC first, then the time is dropped."""
    ts = pd.Series(pd.to_datetime(values))
    if ts.dt.tz is not None:
        ts = ts.dt.tz_convert("UTC").dt.tz_localize(None)
    return ts.dt.normalize()


def first_seen(ohlcv: pd.DataFrame) -> pd.Series:
    """Each slug's first date with close > 0. Pass the coin's whole history, not a window."""
    ohlcv = normalize(ohlcv)
    return ohlcv[ohlcv["close"] > 0].groupby("slug")["date"].min()


def day_counts(ohlcv: pd.DataFrame) -> pd.Series:
    """Coins with close > 0 per date."""
    ohlcv = normalize(ohlcv)
    return ohlcv[ohlcv["close"] > 0].groupby("date")["slug"].nunique()


def coverage(counts: pd.Series, day) -> float:
    """day's coin count over the count on the latest earlier date with rows (NaN without one)."""
    day = pd.Timestamp(day)
    prev = counts[counts.index < day]
    return float(counts.get(day, 0) / prev.iloc[-1]) if len(prev) and prev.iloc[-1] > 0 else float("nan")


def universe_by_day(ohlcv: pd.DataFrame, seen: pd.Series) -> pd.DataFrame:
    """The top-100 graded universe per date (dates x slugs, bool), built as compute() builds it."""
    ohlcv = normalize(ohlcv)
    return build_full(ohlcv, daily_grades(prism_ranks(ohlcv, seen)))["universe"]


def pick_as_of(ohlcv: pd.DataFrame, today: date, seen: pd.Series) -> pd.Timestamp:
    """The latest complete OHLCV date on or before today (UTC). ohlcv is the frame compute() will read.

    A date is complete (Ruling S4) when it has at least MIN_COINS coins, at least MIN_COVERAGE of the
    coins on the previous date with rows, and a row for every coin in that previous date's top-100
    universe. Cross-sectional ranks shift on a partial day, so an incomplete date is skipped for the one
    before it (DB-D's pull runs to today + 1, so its last date is often partial). Raise StaleData when no
    date at most MAX_LAG_DAYS old is complete."""
    today = pd.Timestamp(today)
    ohlcv = normalize(ohlcv)
    ohlcv = ohlcv[ohlcv["date"] <= today]
    counts = day_counts(ohlcv)
    if counts.empty:
        raise StaleData(f"no OHLCV rows on or before {today.date()}")
    oldest = today - pd.Timedelta(days=MAX_LAG_DAYS)
    candidates = [d for d in counts.index[::-1] if d >= oldest]
    if not candidates:
        raise StaleData(f"latest OHLCV date {counts.index[-1].date()} is older than {MAX_LAG_DAYS} days "
                        f"before {today.date()}")
    # each candidate is judged against the universe of the date before it, which the candidate's own
    # rows cannot change (the universe on t uses data <= t)
    univ = universe_by_day(ohlcv[ohlcv["date"] < candidates[0]], seen)
    have = ohlcv[ohlcv["close"] > 0].groupby("date")["slug"].agg(set)
    why = []
    for d in candidates:
        prev = counts.index[counts.index < d]
        cov = coverage(counts, d)
        if len(prev) and prev[-1] in univ.index:
            row = univ.loc[prev[-1]]
            lost = sorted(set(row.index[row.fillna(False).astype(bool)]) - have.get(d, set()))
        else:  # fail closed: without the previous date's universe the day cannot be judged
            lost = ["(no universe for the previous date)"]
        if counts[d] >= MIN_COINS and cov >= MIN_COVERAGE and not lost:
            return d
        why.append(f"{d.date()}: {int(counts[d])} coins, coverage {cov:.3f}, top-100 missing {lost[:5]}")
        log.warning("OHLCV date %s is incomplete: %s", d.date(), why[-1])
    raise StaleData(f"no complete OHLCV date since {oldest.date()}: " + "; ".join(why))


def check_fresh(ohlcv: pd.DataFrame, today: date, held_slugs=()) -> list[str]:
    """Raise StaleData unless yesterday (UTC) is loaded for at least MIN_COINS coins; raise ValueError if
    volume is not USD. Return the held coins without a row for yesterday, with a warning: they do not
    fail the run (Ruling S3), since the record marks them at their last close and exits them as delisted
    only after DELIST_GRACE_DAYS without rows."""
    ohlcv = normalize(ohlcv)
    yesterday = pd.Timestamp(today) - pd.Timedelta(days=1)
    latest = ohlcv["date"].max()
    if pd.isna(latest) or latest < yesterday:
        raise StaleData(f"latest OHLCV date {latest} is before yesterday {yesterday.date()}")
    have = set(ohlcv.loc[(ohlcv["date"] == yesterday) & (ohlcv["close"] > 0), "slug"])
    if len(have) < MIN_COINS:
        raise StaleData(f"only {len(have)} coins have a row for {yesterday.date()}, need {MIN_COINS}")
    check_usd_volume(ohlcv[ohlcv["date"] <= yesterday])
    missing = sorted(set(held_slugs) - have)
    if missing:
        log.warning("held coins without a row for %s: %s", yesterday.date(), missing)
    return missing


def _parts(ohlcv: pd.DataFrame, seen: pd.Series) -> pd.DataFrame:
    """prism.features.price_parts with history_days counted from first_seen."""
    parts = price_parts(ohlcv)
    missing = sorted(set(parts["slug"]) - set(seen.index))
    if missing:
        raise ValueError(f"first_seen has no date for {len(missing)} slugs, e.g. {missing[:5]}")
    seen = pd.Series(utc_days(seen).to_numpy(), index=seen.index)
    parts["history_days"] = (parts["date"] - parts["slug"].map(seen)).dt.days
    return parts


def prism_ranks(ohlcv: pd.DataFrame, seen: pd.Series) -> pd.DataFrame:
    """prism.research.build_panel's rank steps on OHLCV alone (no DMV, on-chain or news parts)."""
    return part_ranks(_parts(ohlcv, seen), daily_universe(ohlcv), LONG_SHARE)


def why_text(ranks) -> str | None:
    """'{strengths}, but {weakness}.' from the two highest part ranks and the lowest (Ruling W1: never claim
    what the ranks do not support). A top part is a strength, named by its high phrase, only at rank >= 50;
    with none it reads 'No standout strengths; {weakness}.' The lowest part takes its low phrase only below
    50, else '{part} is its relative weak spot'. A missing part is skipped and a tie keeps WHY_PHRASES'
    order. None with fewer than two parts; no weakness clause with only two."""
    have = [(p, float(ranks[p])) for p in WHY_PHRASES if p in ranks and pd.notna(ranks[p])]
    if len(have) < 2:
        return None
    order = sorted(have, key=lambda kv: -kv[1])
    strengths = " and ".join(WHY_PHRASES[p][0] for p, r in order[:2] if r >= WEAK_BELOW)
    weakness = None
    if len(order) > 2:
        p, r = order[-1]
        weakness = WHY_PHRASES[p][1] if r < WEAK_BELOW else f"{p.lower()} is its relative weak spot"
    if not strengths:
        text = "No standout strengths" + (f"; {weakness}" if weakness else "")
    else:
        text = strengths + (f", but {weakness}" if weakness else "")
    return text[0].upper() + text[1:] + "."


def prism_market(as_of, g: pd.DataFrame, parts_day: pd.DataFrame) -> pd.DataFrame:
    """One row: graded coins, the share of them in a crash (raw close more than 50% below the 90-day high
    close, prism.grade.market_health), and the median grade."""
    as_of = pd.Timestamp(as_of)
    graded = g["status"] == "graded"
    crash = market_health(parts_day, g)
    return pd.DataFrame([{
        "date": as_of, "n_graded": int(graded.sum()), "crash_share": float(crash.get(as_of, np.nan)),
        "median_grade": float(g.loc[graded, "grade"].median()),
    }], columns=PRISM_MARKET_COLUMNS)


def dmv_reads(frame: pd.DataFrame, ranks_day: pd.DataFrame, seen: pd.Series, as_of,
              choices: TrendChoices) -> pd.DataFrame:
    """Trend, trend quality, risk-adjusted return and the direction word on as_of for the coins
    trend.reads.graded_for_trend keeps (Prism-graded, 90+ days of history), ranked among them.

    The adapter: features from the frame's last TREND_LOOKBACK_DAYS; ranks_day (production's Prism ranks
    for as_of) as the panel; first_seen as each slug's first OHLCV row."""
    as_of = pd.Timestamp(as_of)
    recent = frame[(frame["date"] >= as_of - pd.Timedelta(days=TREND_LOOKBACK_DAYS)) & (frame["date"] <= as_of)]
    feats = window_features(recent)
    feats = feats[feats["date"] == as_of].reset_index(drop=True)
    first = pd.DataFrame({"slug": seen.index, "date": utc_days(seen).to_numpy()})
    panel = ranks_day.reset_index(drop=True)
    g = panel[["slug", "date"]].assign(graded=graded_for_trend(panel, first).to_numpy(bool))
    g = feats[["slug", "date"]].merge(g, on=["slug", "date"], how="left", validate="one_to_one")
    graded = pd.Series(g["graded"].astype("boolean").fillna(False).to_numpy(bool), index=feats.index)
    r = reads(feats, graded, panel, choices.long_share)
    out = pd.DataFrame({
        "date": as_of, "slug": feats["slug"], "trend": r["trend_c"], "trend_quality": r["base_vol"],
        "risk_adj_return": r["rar_c"], "direction": direction(feats, choices.long_share, choices.strong),
    }, columns=DMV_COLUMNS)
    return out[graded.to_numpy()].sort_values("slug", ignore_index=True)


def _status(g: pd.DataFrame) -> pd.Series:
    """'graded', or why not: pegged, too thin to trade, under 30 days of history, core parts missing."""
    return g["status"].where(g["status"] == "graded", g["reason"])


def trail_rule(cfg: Config) -> str:
    k = f"{cfg.k:g}"
    return (f"Enter at the next open. Stop {k} × ATR(14) below your fill. At +{TARGET_R:g}R sell half and move "
            f"the stop to your entry, then trail it {k} × ATR(14) below the best close. Exit at the next open "
            f"after a close below the 50-day average, a Bitcoin close below its 200-day average, or "
            f"{TIME_STOP_DAYS} days without reaching +1R.")


def _sim_tables(res, inp, live_start, as_of):
    t = res.trades
    if t.empty:  # no trades yet (the first days after launch): the empty frame's dates are untyped
        t = t.astype({"entry_date": "datetime64[ns]", "exit_date": "datetime64[ns]"})
    trades = pd.DataFrame({
        "trade_id": t["slug"] + ":" + t["entry_date"].dt.strftime("%Y-%m-%d"),
        "slug": t["slug"], "entry_date": t["entry_date"], "entry_px": t["entry_px"], "stop0": t["stop0"],
        "exit_date": t["exit_date"], "exit_px": t["exit_px"], "reason": t["reason"],
        "r_multiple": t["r_multiple"], "pnl": t["pnl"],
        "status": np.where(t["reason"] == "open", "open", "closed"),
    }, columns=TRADE_COLUMNS)
    eq = res.equity["equity"]
    btc = inp.close_c[BTC].ffill().loc[live_start:as_of]
    entered = t["entry_date"].to_numpy()[None, :] <= eq.index.to_numpy()[:, None]
    exit_d = t["exit_date"].fillna(pd.Timestamp.max).to_numpy()
    still = exit_d[None, :] > eq.index.to_numpy()[:, None]
    equity = pd.DataFrame({
        "date": eq.index, "equity": eq.to_numpy(),
        "btc_equity": (START_EQUITY * btc / btc.iloc[0]).reindex(eq.index).to_numpy(),
        "drawdown": (eq / eq.cummax() - 1.0).to_numpy(),
        "open_trades": (entered & still).sum(axis=1),
    }, columns=EQUITY_COLUMNS)
    return trades, equity


def _guarded(name: str, build):
    try:
        return build()
    except Exception:
        log.exception("%s failed; the signals tables are still written and %s is left as it was", name, name)
        return None


def compute(ohlcv: pd.DataFrame, as_of: date, live_start: date, rules: Config, *,
            first_seen: pd.Series, sha: str = "unknown", trend: TrendChoices | None = None) -> Outputs:
    """The tables for as_of. ohlcv must reach back to live_start - HISTORY_DAYS; first_seen is each slug's
    first date with close > 0 over its whole history (see first_seen()). trend defaults to the stored
    choices (load_trend_choices()).

    prism_market and dmv_reads are descriptive extras and must never stop the signals: each is computed in
    a guarded block, and a failure logs the traceback and leaves that field None (Outputs.failed_extras)."""
    if rules.book != "long":
        raise ValueError(f"only long books ship, got {rules.name}")
    as_of, live_start = pd.Timestamp(as_of), pd.Timestamp(live_start)
    if live_start > as_of:
        raise ValueError(f"live_start {live_start.date()} is after as_of {as_of.date()}")
    start = live_start - pd.Timedelta(days=HISTORY_DAYS)
    ohlcv = normalize(ohlcv)
    if ohlcv["date"].min() > start:
        raise ValueError(f"OHLCV starts {ohlcv['date'].min().date()}, needs {start.date()}")
    frame = ohlcv[(ohlcv["date"] >= start) & (ohlcv["date"] <= as_of)]
    today_rows = frame[(frame["date"] == as_of) & (frame["close"] > 0)]
    if today_rows.empty:
        raise StaleData(f"no OHLCV rows for {as_of.date()}")

    parts = _parts(frame, first_seen)
    ranks = part_ranks(parts, daily_universe(frame), LONG_SHARE)
    grades = daily_grades(ranks)
    day = ranks[ranks["date"] == as_of]
    g = grade(day, W)
    why = pd.Series([why_text(r) for r in day[list(PART_COLUMNS)].to_dict("records")], index=day.index,
                    dtype=object).where(g["status"] == "graded")
    prism_scores = pd.DataFrame({"date": as_of, "slug": g["slug"], "grade": g["grade"], "status": _status(g),
                                 **{c: day[p] for p, c in PART_COLUMNS.items()}, "why": why},
                                columns=PRISM_COLUMNS)
    prism_scores = prism_scores.sort_values("slug", ignore_index=True)
    prism_mkt = _guarded("prism_market", lambda: prism_market(as_of, g, parts[parts["date"] == as_of]))
    reads_day = _guarded("dmv_reads", lambda: dmv_reads(
        frame, day, first_seen, as_of, load_trend_choices() if trend is None else trend))

    inp = inputs_from_ohlcv(frame, grades)
    if not inp.universe.loc[as_of].any():
        raise StaleData(f"no graded top-{len(inp.universe.columns)} universe on {as_of.date()}")
    feat = features(inp)
    reg = regime(feat, rules.regime).loc[as_of]
    btc = feat["btc"].loc[as_of]
    if btc[["btc_close", "btc_ma200"]].isna().any():
        raise StaleData(f"bitcoin close or 200-day average missing on {as_of.date()}")
    strength = entries(feat, inp, rules.entry, "long", rules.risk_floor).loc[as_of].dropna()
    window_open = bool(reg["bull"]) and len(strength) > 0
    market = pd.DataFrame([{
        "date": as_of, "mode": "bull" if reg["bull"] else "bear", "window_open": window_open,
        "n_breakouts": int(len(strength)), "btc_close": float(btc["btc_close"]),
        "btc_ma200": float(btc["btc_ma200"]), "rules_version": f"{rules.name}@{sha}", "stale_held": "",
        "coverage": coverage(day_counts(frame), as_of),
    }], columns=MARKET_COLUMNS)

    watchlist = pd.DataFrame(columns=WATCHLIST_COLUMNS)
    if window_open:
        order = sorted(strength.index, key=lambda s: (-strength[s], s))  # as the simulator ranks them
        ref = inp.close.loc[as_of, order]
        atr = feat["atr14"].loc[as_of, order]
        risk = rules.k * atr
        symbol = today_rows.drop_duplicates("slug", keep="last").set_index("slug")["symbol"]
        gday = g.set_index("slug")
        watchlist = pd.DataFrame({
            "date": as_of, "slug": order, "symbol": symbol.reindex(order).to_numpy(),
            "strength": strength[order].to_numpy(), "ref_price": ref.to_numpy(), "atr14": atr.to_numpy(),
            "stop": (ref - risk).to_numpy(), "trail_rule": trail_rule(rules),
            "size_pct": (100 * np.minimum(RISK * ref / risk, MAX_NOTIONAL)).to_numpy(),
            "grade": gday["grade"].reindex(order).to_numpy(), "label": LABEL,
        }, columns=WATCHLIST_COLUMNS)
        floor = -np.inf if rules.risk_floor is None else rules.risk_floor
        ok = gday["status"].reindex(order).eq("graded").all() and (watchlist["grade"] >= floor).all()
        if not ok:
            raise AssertionError(f"watchlist holds an ungraded, pegged or under-floor coin on {as_of.date()}")

    res = simulate(inp, feat, rules, live_start, as_of, funding=FUNDING, cost=COST,
                   delist_grace_days=DELIST_GRACE_DAYS)
    held = set(res.trades.loc[res.trades["reason"] == "open", "slug"])
    late = sorted(held - set(today_rows["slug"]))
    if late:  # Ruling S3: marked at the last close by the simulator's grace, not a failure
        log.warning("held coins without a row for %s: %s", as_of.date(), late)
        market["stale_held"] = ",".join(late)
    trades, equity = _sim_tables(res, inp, live_start, as_of)
    return Outputs(prism_scores, market, watchlist, trades, equity, prism_mkt, reads_day)
