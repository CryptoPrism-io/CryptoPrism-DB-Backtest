"""The daily computation, pure (no database): OHLCV in, the five signals tables out.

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
"""
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from portfolio.data import W, daily_grades
from prism.features import price_parts
from prism.grade import grade, part_ranks
from prism.universe import daily_universe
from signals.data import check_usd_volume, inputs_from_ohlcv
from signals.features import BTC, features
from signals.page import LABEL
from signals.rules import entries, regime
from signals.sim import MAX_NOTIONAL, RISK, TARGET_R, TIME_STOP_DAYS, Config, simulate

FROZEN_RULES = Path("reports/signals/research/frozen_rules.json")
LONG_SHARE = 0.5  # the blend the 30/50/10/10 weights were chosen on (panel_*_0.5)
HISTORY_DAYS = 420
FUNDING, COST = 0.10, 0.002
DELIST_GRACE_DAYS = 7
MIN_COINS = 500
START_EQUITY = 100.0

PRISM_COLUMNS = ["date", "slug", "grade", "status", "liquidity", "volatility", "drawdown", "tail_risk"]
MARKET_COLUMNS = ["date", "mode", "window_open", "n_breakouts", "btc_close", "btc_ma200", "rules_version"]
WATCHLIST_COLUMNS = ["date", "slug", "symbol", "strength", "ref_price", "atr14", "stop", "trail_rule",
                     "size_pct", "grade", "label"]
TRADE_COLUMNS = ["trade_id", "slug", "entry_date", "entry_px", "stop0", "exit_date", "exit_px", "reason",
                 "r_multiple", "pnl", "status"]
EQUITY_COLUMNS = ["date", "equity", "btc_equity", "drawdown", "open_trades"]
PART_COLUMNS = {"Liquidity": "liquidity", "Volatility": "volatility", "Drawdown": "drawdown",
                "Tail risk": "tail_risk"}


class StaleData(Exception):
    """The OHLCV is late or partial: the job must write nothing."""


@dataclass
class Outputs:
    prism_scores: pd.DataFrame
    market: pd.DataFrame
    watchlist: pd.DataFrame
    trades: pd.DataFrame
    equity: pd.DataFrame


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
    ts = pd.to_datetime(ohlcv["timestamp"])
    if ts.dt.tz is not None:
        ts = ts.dt.tz_convert("UTC").dt.tz_localize(None)
    return ohlcv.assign(date=ts.dt.normalize()).drop(columns="timestamp")


def first_seen(ohlcv: pd.DataFrame) -> pd.Series:
    """Each slug's first date with close > 0. Pass the coin's whole history, not a window."""
    ohlcv = normalize(ohlcv)
    return ohlcv[ohlcv["close"] > 0].groupby("slug")["date"].min()


def check_fresh(ohlcv: pd.DataFrame, today: date, held_slugs=()) -> None:
    """Raise StaleData unless yesterday (UTC) is loaded for at least MIN_COINS coins and every held coin;
    raise ValueError if volume is not USD."""
    ohlcv = normalize(ohlcv)
    yesterday = pd.Timestamp(today) - pd.Timedelta(days=1)
    latest = ohlcv["date"].max()
    if pd.isna(latest) or latest < yesterday:
        raise StaleData(f"latest OHLCV date {latest} is before yesterday {yesterday.date()}")
    have = set(ohlcv.loc[(ohlcv["date"] == yesterday) & (ohlcv["close"] > 0), "slug"])
    if len(have) < MIN_COINS:
        raise StaleData(f"only {len(have)} coins have a row for {yesterday.date()}, need {MIN_COINS}")
    missing = sorted(set(held_slugs) - have)
    if missing:
        raise StaleData(f"held coins without a row for {yesterday.date()}: {missing}")
    check_usd_volume(ohlcv[ohlcv["date"] <= yesterday])


def prism_ranks(ohlcv: pd.DataFrame, seen: pd.Series) -> pd.DataFrame:
    """prism.research.build_panel's rank steps on OHLCV alone (no DMV, on-chain or news parts)."""
    parts = price_parts(ohlcv)
    missing = sorted(set(parts["slug"]) - set(seen.index))
    if missing:
        raise ValueError(f"first_seen has no date for {len(missing)} slugs, e.g. {missing[:5]}")
    parts["history_days"] = (parts["date"] - parts["slug"].map(pd.to_datetime(seen))).dt.days
    return part_ranks(parts, daily_universe(ohlcv), LONG_SHARE)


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


def compute(ohlcv: pd.DataFrame, as_of: date, live_start: date, rules: Config, *,
            first_seen: pd.Series, sha: str = "unknown") -> Outputs:
    """The five tables for as_of. ohlcv must reach back to live_start - HISTORY_DAYS; first_seen is
    each slug's first date with close > 0 over its whole history (see first_seen())."""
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

    ranks = prism_ranks(frame, first_seen)
    grades = daily_grades(ranks)
    day = ranks[ranks["date"] == as_of]
    g = grade(day, W)
    prism_scores = pd.DataFrame({"date": as_of, "slug": g["slug"], "grade": g["grade"], "status": _status(g),
                                 **{c: day[p] for p, c in PART_COLUMNS.items()}}, columns=PRISM_COLUMNS)
    prism_scores = prism_scores.sort_values("slug", ignore_index=True)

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
        "btc_ma200": float(btc["btc_ma200"]), "rules_version": f"{rules.name}@{sha}",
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
    if late:
        raise StaleData(f"held coins without a row for {as_of.date()}: {late}")
    trades, equity = _sim_tables(res, inp, live_start, as_of)
    return Outputs(prism_scores, market, watchlist, trades, equity)
