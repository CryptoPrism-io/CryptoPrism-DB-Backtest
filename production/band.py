"""The expected band the weekly report checks the live record against.

    python -m production.band    # local only: needs the sealed research data in data/

The band comes from the research's walk-forward long-only book (the book the bar was run on), 2018-2025:
its weekly returns and its 4-week drawdowns. Rebuilding that book needs the sealed inputs, which the
Action does not have, so the band is built once here and committed as reports/signals/live/expected_band.json;
the weekly job only reads it.

The book is rebuilt from the yearly picks in reports/signals/research/picks.json: each pick runs over
2014-01-01..2025-11-30 (signals.sim.simulate at the ranking funding) and signals.research.chain joins
year Y's returns from Y's pick, exactly as research.walk_forward does. The build refuses to write unless
every year's Sharpe equals the research's year_table.csv.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BAND_PATH = Path("reports/signals/live/expected_band.json")
RESEARCH = Path("reports/signals/research")
PCT_LO, PCT_HI = 5, 95
DD_WEEKS = 4


def weekly_returns(ret: pd.Series) -> pd.Series:
    """Daily returns compounded into Monday-to-Sunday weeks, labelled by the Sunday."""
    return (1.0 + ret).resample("W-SUN").prod() - 1.0


def window_drawdown(path) -> float:
    """Worst peak-to-trough fall along an equity path (<= 0). The path's first value is the base."""
    p = np.asarray(path, float)
    p = p[~np.isnan(p)]
    if len(p) == 0:
        return 0.0
    return float(np.min(p / np.maximum.accumulate(p)) - 1.0)


def rolling_drawdowns(equity: pd.Series, weeks: int = DD_WEEKS) -> pd.Series:
    """For each Sunday with `weeks` full weeks behind it: the drawdown along the path that starts at the
    equity of the Sunday `weeks` weeks earlier and runs through every day up to this Sunday."""
    eq = equity.asfreq("D").ffill()
    sundays = eq.index[eq.index.dayofweek == 6]
    out = {}
    for s in sundays:
        base = s - pd.Timedelta(days=7 * weeks)
        if base < eq.index[0]:
            continue
        out[s] = window_drawdown(eq.loc[base:s].to_numpy())
    return pd.Series(out, dtype=float)


def band_from_book(ret: pd.Series) -> dict:
    """The band numbers from a daily return series (the walk-forward book's)."""
    weeks = weekly_returns(ret)
    eq = 100.0 * (1.0 + ret).cumprod()
    # the day before the first return is the 100 the book starts from
    eq = pd.concat([pd.Series([100.0], index=[ret.index[0] - pd.Timedelta(days=1)]), eq])
    dd = rolling_drawdowns(eq)
    return {
        "weekly_return": {"p5": float(np.percentile(weeks, PCT_LO)), "p50": float(np.percentile(weeks, 50)),
                          "p95": float(np.percentile(weeks, PCT_HI)), "n_weeks": int(len(weeks)),
                          "share_zero": float((weeks.abs() < 1e-12).mean())},
        "drawdown_4w": {"p5": float(np.percentile(dd, PCT_LO)), "p50": float(np.percentile(dd, 50)),
                        "worst": float(dd.min()), "n_windows": int(len(dd))},
        "first_week_end": weeks.index[0].date().isoformat(), "last_week_end": weeks.index[-1].date().isoformat(),
    }


def trade_stats(trades: pd.DataFrame) -> dict:
    """Win rate (net P&L above zero) and R per trade, as research.entry_stats counts them."""
    r = trades["r_multiple"].astype(float)
    return {"n": int(len(trades)), "win_rate": float((trades["pnl"] > 0).mean()), "avg_r": float(r.mean()),
            "sd_r": float(r.std(ddof=1))}


def build(research_dir: Path = RESEARCH) -> dict:
    from signals import research
    from signals.data import SEAL_DATE, load
    from signals.features import features
    from signals.sim import Config, simulate

    picks_file = json.loads((research_dir / "picks.json").read_text())
    if picks_file["shipped"] != "long-only":
        raise ValueError(f"picks.json ships {picks_file['shipped']}, the band is built for the long-only book")
    names = {int(y): n for y, n in picks_file["long_only"].items()}
    inp = load()
    feat = features(inp)
    cfgs = {}
    for n in set(names.values()):
        r, e, k, f, b = n.split("-")
        cfgs[n] = Config(r, e, float(k[1:]), None if f == "fnone" else float(f[1:]), {"L": "long", "LS": "long_short"}[b])
        if cfgs[n].name != n:
            raise ValueError(f"cannot parse config {n}")
    runs = {n: simulate(inp, feat, c, research.START, research.END, funding=research.RANK_FUNDING).equity
            for n, c in cfgs.items()}
    book = research.chain({y: cfgs[n] for y, n in names.items()}, runs)

    year_table = pd.read_csv(research_dir / "year_table.csv").set_index("year")
    mine = research.yearly_sharpe(book, sorted(names))
    for y, sh in mine.items():
        want = year_table.loc[y, "long_only_sharpe"]
        if not (np.isnan(sh) and np.isnan(want)) and not np.isclose(sh, want, rtol=0, atol=1e-9):
            raise AssertionError(f"rebuilt book Sharpe {sh} in {y} differs from year_table.csv {want}")

    trades = pd.read_csv(research_dir / "trades.csv")
    oos = trade_stats(trades[trades["source"] == "picks"])
    stats = pd.read_csv(research_dir / "entry_stats.csv")
    row = stats[(stats["source"] == "picks") & (stats["side"] == "long")].iloc[0]
    if not (np.isclose(oos["win_rate"], row["win_rate"]) and np.isclose(oos["avg_r"], row["avg_r"])):
        raise AssertionError("trades.csv picks stats differ from entry_stats.csv")

    return {
        **band_from_book(book["ret"]),
        "research_trades": oos,
        "how": ("Walk-forward long-only book of the signals research (picks.json long_only), rebuilt by "
                "production.band from the sealed data (<= " + SEAL_DATE.date().isoformat() + "): each yearly pick "
                "simulated over 2014-01-01..2025-11-30 at 10% funding, year Y's daily returns taken from Y's "
                "pick (signals.research.chain). Its yearly Sharpe matched year_table.csv to 1e-9 in every year. "
                "weekly_return: daily returns compounded Monday..Sunday, 2018-01-01..2025-11-30, "
                f"{PCT_LO}th/50th/{PCT_HI}th percentiles (numpy linear). drawdown_4w: for each Sunday, the worst "
                "fall along the equity path from the Sunday 4 weeks earlier to this Sunday; 5th percentile and "
                "median. research_trades: the out-of-sample trades the yearly picks opened in their own year "
                "(trades.csv source=picks): win = net P&L > 0, R = gross P&L / initial risk."),
        "yearly_sharpe_check": {str(y): (None if np.isnan(v) else float(v)) for y, v in mine.items()},
    }


def main() -> int:
    band = build()
    BAND_PATH.parent.mkdir(parents=True, exist_ok=True)
    BAND_PATH.write_text(json.dumps(band, indent=2) + "\n")
    print(json.dumps({k: band[k] for k in ("weekly_return", "drawdown_4w", "research_trades")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
