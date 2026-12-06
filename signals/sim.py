"""Trade-level simulator: slots, risk sizing, stops, partial target, trail, exits, costs, funding.

Ruling P1: decisions (entries, ranking, stop levels, trail, close-based exits) use raw prices and
features dated <= t. Fills and P&L use cleaned prices (inp.*_c).

Timing: a signal on day t's close enters at t+1's cleaned open. Each later day, per open trade:
  open:     a gap through the stop fills at the open (a gap through target_1 fills half at the open);
  intraday: the stop first (cleaned low/high), then target_1 at entry +/- 2R (half off, stop to
            entry, trailing on);
  close:    trail = best raw close -/+ k * atr14_t; close-based exits (trend break, regime against
            the side, time stop) are judged on t's raw close and fill at t+1's cleaned open.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from signals.data import JUMP_DOWN, JUMP_UP
from signals.rules import SLOTS, eligible, entries, regime

START_EQUITY = 100.0
RISK = 0.01
MAX_NOTIONAL = 0.20
MAX_GROSS = 2.0
TARGET_R = 2.0
TIME_STOP_DAYS = 21
TRADE_COLUMNS = ["slug", "side", "entry_date", "entry_px", "stop0", "exit_date", "exit_px", "reason",
                 "r_multiple", "fees", "funding", "pnl", "units"]


@dataclass(frozen=True)
class Config:
    regime: str = "A"
    entry: str = "ALL"
    k: float = 2.0
    risk_floor: float | None = None
    book: str = "long"
    rank: str | None = None  # research only (signals.ranks): reorder long candidates; None keeps the rule's strength

    @property
    def name(self) -> str:
        floor = "none" if self.risk_floor is None else f"{self.risk_floor:g}"
        book = "L" if self.book == "long" else "LS"
        name = f"{self.regime}-{self.entry}-k{self.k:g}-f{floor}-{book}"
        return name if self.rank is None else f"{name}-r{self.rank}"


@dataclass
class Result:
    equity: pd.DataFrame
    trades: pd.DataFrame
    open_counts: pd.DataFrame  # real run's new trades per entry date: columns long, short
    config: Config
    shortfall: int = 0  # random mode: trades the counts asked for that could not be opened


@dataclass(eq=False)
class _Trade:
    j: int
    sign: int  # +1 long, -1 short
    entry_i: int
    entry_px: float
    stop0: float
    r: float
    units: float
    units0: float
    stop: float
    target: float
    best: float
    fees: float
    funding: float = 0.0
    partial: bool = False
    reached_1r: bool = False
    exit_value: float = 0.0  # sum of units x price over exit legs
    pending: str | None = None


# Entry strengths are the slow part of a config (about 2 s for ALL); a grid reuses them across k,
# regime and book. Keyed on object identity, holding references so ids cannot be recycled.
_CACHE: list = []
_CACHE_SIZE = 24


def _cached(inp, feat, key, make):
    for c_inp, c_feat, c_key, val in _CACHE:
        if c_inp is inp and c_feat is feat and c_key == key:
            return val
    val = make()
    _CACHE.append((inp, feat, key, val))
    del _CACHE[:-_CACHE_SIZE]
    return val


def _strength(inp, feat, kind, side, floor):
    return _cached(inp, feat, ("strength", kind, side, floor), lambda: entries(feat, inp, kind, side, floor))


def _long_strength(inp, feat, cfg):
    s = _strength(inp, feat, cfg.entry, "long", cfg.risk_floor)
    if cfg.rank is None:
        return s
    from signals.ranks import rescore
    return _cached(inp, feat, ("rank", cfg.entry, cfg.risk_floor, cfg.rank), lambda: rescore(feat, inp, s, cfg.rank))


def _eligible(inp, feat, side, floor):
    """The real book's non-signal gates (rules.eligible), for the random control."""
    return _cached(inp, feat, ("eligible", side, floor), lambda: eligible(feat, inp, side, floor))


def _arr(df, idx, cols, dtype=float, fill=np.nan):
    return df.reindex(index=idx, columns=cols).fillna(fill).to_numpy(dtype=dtype)


class _Book:
    def __init__(self, inp, feat, cfg, start, end, funding, cost, slot_cap=True, slots=None, delist_grace_days=0):
        self.cfg, self.funding, self.cost, self.slot_cap = cfg, funding, cost, slot_cap
        self.grace = int(delist_grace_days)
        idx = inp.close_c.index
        cols = inp.close_c.columns
        self.cols = np.asarray(cols)
        self.dates = idx
        self.o, self.h, self.l = (_arr(getattr(inp, k), idx, cols) for k in ("open_c", "high_c", "low_c"))
        self.c = _arr(inp.close_c, idx, cols)
        self.c_ff = _arr(inp.close_c.ffill(), idx, cols)
        self.rc = _arr(inp.close, idx, cols)
        self.rh, self.rl = _arr(inp.high, idx, cols), _arr(inp.low, idx, cols)
        jump = inp.raw_jump.reindex(index=idx, columns=cols).fillna(False).astype(bool)
        raw_close = inp.close.reindex(index=idx, columns=cols)
        # causal mark for decisions (sizing, gross cap): raw close, a jump day keeps the last good one
        self.mark = _arr(raw_close.mask(jump).ffill(), idx, cols)
        prev = _arr(raw_close.ffill().shift(1), idx, cols)
        with np.errstate(invalid="ignore"):
            bad_hl = (self.rh > JUMP_UP * prev) | (self.rl < JUMP_DOWN * prev)
        self.hl_ok = ~(bad_hl | jump.to_numpy(bool) | np.isnan(self.rh) | np.isnan(self.rl))
        self.atr = _arr(feat["atr14"], idx, cols)
        self.ma50 = _arr(feat["ma50"], idx, cols)
        self.jump = _arr(inp.raw_jump, idx, cols, bool, False)
        reg = regime(feat, cfg.regime).reindex(idx)
        self.bull = reg["bull"].fillna(False).to_numpy(bool)
        self.slots = reg["slots"].fillna(0).to_numpy(int)
        if slots is not None:  # scale the regime's slot count, so regime B's halving keeps its ratio
            self.slots = self.slots * int(slots) // SLOTS
        self.strength = {"long": _arr(_long_strength(inp, feat, cfg), idx, cols)}
        self.elig = {"long": _arr(_eligible(inp, feat, "long", cfg.risk_floor), idx, cols, bool, False)}
        if cfg.book == "long_short":
            self.strength["short"] = _arr(_strength(inp, feat, cfg.entry, "short", None), idx, cols)
            self.elig["short"] = _arr(_eligible(inp, feat, "short", None), idx, cols, bool, False)
        has = ~np.isnan(self.c)
        last = len(idx) - 1 - np.argmax(has[::-1], axis=0)
        self.last = np.where(has.any(axis=0), last, -1)
        self.i0 = int(idx.searchsorted(pd.Timestamp(start), "left"))
        self.i1 = int(idx.searchsorted(pd.Timestamp(end), "right")) - 1
        self.cash = START_EQUITY
        self.open: list[_Trade] = []
        self.closed: list[_Trade] = []
        self.exit_info: dict = {}
        self.traded = 0.0

    # fills -----------------------------------------------------------------------------------

    def _fill(self, t: _Trade, units: float, px: float) -> None:
        notional = units * px
        self.cash += t.sign * notional - self.cost * notional
        t.fees += self.cost * notional
        t.exit_value += notional
        t.units -= units
        self.traded += notional

    def _exit(self, t: _Trade, i: int, px: float, reason: str) -> None:
        self._fill(t, t.units, px)
        self.open.remove(t)
        self.closed.append(t)
        self.exit_info[id(t)] = (i, reason)

    def _enter(self, i: int, j: int, sign: int, units: float, px: float, r: float) -> _Trade:
        notional = units * px
        fee = self.cost * notional
        self.cash -= sign * notional + fee
        self.traded += notional
        t = _Trade(j=j, sign=sign, entry_i=i, entry_px=px, stop0=px - sign * r, r=r, units=units,
                   units0=units, stop=px - sign * r, target=px + sign * TARGET_R * r, best=np.nan, fees=fee)
        self.open.append(t)
        return t

    # day steps -------------------------------------------------------------------------------

    def _at_open(self, i: int) -> None:
        for t in list(self.open):
            # a coin with no row after its last one exits only once `grace` days have passed with no rows;
            # until then it is marked at its last close (c_ff)
            if i > self.last[t.j] + self.grace and self.last[t.j] >= 0:
                self._exit(t, i, self.c_ff[self.last[t.j], t.j], "delisted")
                continue
            o = self.o[i, t.j]
            if np.isnan(o):
                continue
            s = t.sign
            if t.pending:
                self._exit(t, i, o, t.pending)
            elif s * (o - t.stop) <= 0:
                self._exit(t, i, o, "trail" if t.partial else "stop")

    def _intraday(self, i: int, t: _Trade) -> None:
        j, s = t.j, t.sign
        o, hi, lo = self.o[i, j], self.h[i, j], self.l[i, j]
        if np.isnan(hi) or np.isnan(lo):
            return
        adverse, favour = (lo, hi) if s > 0 else (hi, lo)
        if s * (adverse - t.stop) <= 0:
            self._exit(t, i, t.stop, "trail" if t.partial else "stop")
            return
        if not t.partial and s * (favour - t.target) >= 0:
            px = o if not np.isnan(o) and s * (o - t.target) >= 0 else t.target
            self._fill(t, t.units / 2, px)
            t.partial = True
            t.stop = t.entry_px

    def _at_close(self, i: int) -> None:
        k, bull = self.cfg.k, self.bull[i]
        for t in self.open:
            j, s = t.j, t.sign
            if self.funding and s < 0:
                f = self.funding / 365 * t.units * self.c_ff[i, j]
                self.cash -= f
                t.funding += f
            rc = self.rc[i, j]
            if self.hl_ok[i, j]:
                fav = self.rh[i, j] if s > 0 else self.rl[i, j]
                t.reached_1r |= s * (fav - (t.entry_px + s * t.r)) >= 0
            if np.isnan(rc):
                continue
            if not self.jump[i, j]:
                t.best = rc if np.isnan(t.best) else (max(t.best, rc) if s > 0 else min(t.best, rc))
            if t.partial and not np.isnan(self.atr[i, j]):
                trail = t.best - s * k * self.atr[i, j]
                t.stop = max(t.stop, trail) if s > 0 else min(t.stop, trail)
            ma = self.ma50[i, j]
            if (s > 0 and not bull) or (s < 0 and bull):
                t.pending = "regime"
            elif not np.isnan(ma) and s * (rc - ma) < 0:
                t.pending = "trend"
            elif (self.dates[i] - self.dates[t.entry_i]).days >= TIME_STOP_DAYS and not t.reached_1r:
                t.pending = "time"

    def _value(self, i: int, t: _Trade, causal: bool) -> float:
        px = self.mark[i, t.j] if causal else np.nan
        return t.units * (self.c_ff[i, t.j] if np.isnan(px) else px)

    def _equity(self, i: int, causal: bool = False) -> tuple[float, float]:
        """Equity and gross; reported on cleaned closes, causal=True for decisions (Ruling P1)."""
        marks = [(t.sign, self._value(i, t, causal)) for t in self.open]
        eq = self.cash + sum(s * v for s, v in marks)
        return eq, sum(v for _, v in marks)

    def _side(self, i: int) -> str | None:
        if self.slots[i] <= 0:
            return None
        if self.bull[i]:
            return "long"
        return "short" if self.cfg.book == "long_short" else None

    def _plan(self, i: int, picks, limit=np.inf) -> list:
        """Orders for i+1's open, in order of picks, under the slot and gross caps."""
        eq, _ = self._equity(i, causal=True)
        staying = [t for t in self.open if not t.pending]
        free = min(self.slots[i] - len(staying) if self.slot_cap else np.inf, limit)
        gross = sum(self._value(i, t, True) for t in staying)
        orders = []
        for j in picks:
            if len(orders) >= free:
                break
            px, atr = self.o[i + 1, j], self.atr[i, j]
            if np.isnan(px) or not atr > 0:
                continue
            r = self.cfg.k * atr
            units = min(RISK * eq / r, MAX_NOTIONAL * eq / px)
            if gross + units * px > MAX_GROSS * eq * (1 + 1e-12):
                continue
            gross += units * px
            orders.append((j, units, px, r))
        return orders

    def held(self) -> np.ndarray:
        h = np.zeros(len(self.cols), bool)
        for t in self.open:
            h[t.j] = True
        return h

    def run(self, picker) -> pd.DataFrame:
        n = self.i1 - self.i0 + 1
        out = np.zeros((n, 3))
        orders, sign = [], 1
        for i in range(self.i0, self.i1 + 1):
            self.traded = 0.0
            self._at_open(i)
            for j, u, px, r in orders:
                self._enter(i, j, sign, u, px, r)
            for t in list(self.open):
                self._intraday(i, t)
            self._at_close(i)
            eq, gross = self._equity(i)
            orders = []
            side = self._side(i)
            if side and i < self.i1:
                sign = 1 if side == "long" else -1
                orders = self._plan(i, *picker(self, i, side))
            out[i - self.i0] = (eq, self.traded / eq, 1.0 - gross / eq)
        prev = np.concatenate(([START_EQUITY], out[:-1, 0]))
        return pd.DataFrame({"equity": out[:, 0], "ret": out[:, 0] / prev - 1.0, "turnover": out[:, 1],
                             "cash": out[:, 2]}, index=self.dates[self.i0:self.i1 + 1])

    def trades(self) -> pd.DataFrame:
        rows = []
        for t in self.closed + self.open:
            if t in self.open:
                ex_i, reason = self.i1, "open"
                mark = t.units * self.c_ff[self.i1, t.j]
                value = t.exit_value + mark
                exit_date = pd.NaT
            else:
                ex_i, reason = self.exit_info[id(t)]
                value = t.exit_value
                exit_date = self.dates[ex_i]
            gross = t.sign * (value - t.units0 * t.entry_px)
            rows.append({
                "slug": self.cols[t.j], "side": "long" if t.sign > 0 else "short",
                "entry_date": self.dates[t.entry_i], "entry_px": t.entry_px, "stop0": t.stop0,
                "exit_date": exit_date, "exit_px": value / t.units0, "reason": reason,
                "r_multiple": gross / (t.units0 * t.r), "fees": t.fees, "funding": t.funding,
                "pnl": gross - t.fees - t.funding, "units": t.units0,
            })
        return pd.DataFrame(rows, columns=TRADE_COLUMNS).sort_values(["entry_date", "slug"], ignore_index=True)


def _real_picker(book: _Book, i: int, side: str):
    s = book.strength[side][i]
    cand = np.flatnonzero(~np.isnan(s) & ~book.held())
    # highest strength first, ties by slug ascending
    return cand[np.lexsort((book.cols[cand], -s[cand]))], np.inf


def _random_picker(counts: dict, rng):
    def pick(book: _Book, i: int, side: str):
        n = counts.get((book.dates[i + 1], side), 0)
        if n == 0:
            return [], 0
        ok = book.elig[side][i] & ~book.held() & ~np.isnan(book.o[i + 1]) & (book.atr[i] > 0)
        # the whole shuffled pool: a pick blocked by the gross cap passes to the next coin
        return rng.permutation(np.flatnonzero(ok)), n
    return pick


def _fill_picker(rng):
    """No selection: every free slot goes to a random coin that passes the real book's gates."""
    def pick(book: _Book, i: int, side: str):
        ok = book.elig[side][i] & ~book.held() & ~np.isnan(book.o[i + 1]) & (book.atr[i] > 0)
        return rng.permutation(np.flatnonzero(ok)), np.inf
    return pick


def _counts(trades: pd.DataFrame, dates) -> pd.DataFrame:
    c = trades.groupby(["entry_date", "side"]).size().unstack(fill_value=0)
    return c.reindex(index=dates, columns=["long", "short"], fill_value=0).astype(int)


def simulate(inp, feat, config: Config, start, end, funding: float = 0.10, cost: float = 0.002,
             random_seed: int | None = None, open_counts: pd.DataFrame | None = None,
             random_slot_cap: bool = True, slots: int | None = None, fill_seed: int | None = None,
             delist_grace_days: int = 0) -> Result:
    """Run one config from start to end (inclusive).

    With random_seed, each day opens as many random eligible coins per side as the real run opened
    (open_counts; computed by a real run first when not given), with the same gates, sizing and exits.
    random_slot_cap=False lets the random book exceed its regime slots to hit the counts exactly.
    slots replaces the 10-slot book size (regime B's halving scales with it). With fill_seed, the
    entry signal is dropped: each day every free slot opens a random eligible coin (same exits).
    delist_grace_days: a held coin whose rows stop exits as delisted only after this many days with
    no rows (0, the research setting, exits the day after its last row); the live record uses 7.
    """
    if config.book not in ("long", "long_short"):
        raise ValueError(f"unknown book {config.book!r}")
    if fill_seed is not None:
        book = _Book(inp, feat, config, start, end, funding, cost, slots=slots, delist_grace_days=delist_grace_days)
        eq = book.run(_fill_picker(np.random.default_rng(fill_seed)))
        trades = book.trades()
        return Result(eq, trades, _counts(trades, eq.index), config)
    if random_seed is None or open_counts is None:
        real = _Book(inp, feat, config, start, end, funding, cost, slots=slots, delist_grace_days=delist_grace_days)
        eq = real.run(_real_picker)
        trades = real.trades()
        counts = _counts(trades, eq.index)
        if random_seed is None:
            return Result(eq, trades, counts, config)
        open_counts = counts
    book = _Book(inp, feat, config, start, end, funding, cost, slot_cap=random_slot_cap, slots=slots,
                 delist_grace_days=delist_grace_days)
    want = {(d, side): int(n) for side in ("long", "short") for d, n in open_counts[side].items() if n}
    eq = book.run(_random_picker(want, np.random.default_rng(random_seed)))
    trades = book.trades()
    got = _counts(trades, eq.index)
    shortfall = int((open_counts.reindex_like(got).fillna(0) - got).clip(lower=0).to_numpy().sum())
    return Result(eq, trades, open_counts, config, shortfall)
