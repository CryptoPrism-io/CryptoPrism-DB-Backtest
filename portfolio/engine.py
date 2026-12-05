"""Daily portfolio simulator: weights set at close of rebalance day t, returns from t+1."""

import numpy as np
import pandas as pd


def simulate(
    schedule: dict[pd.Timestamp, pd.Series],
    close: pd.DataFrame,
    cost: float,
    start: float = 100.0,
) -> pd.DataFrame:
    """Simulate a rebalanced long-only portfolio on daily closes.

    Returns one row per day from the first rebalance day to the last close day:
    equity, ret (daily simple return), turnover (on rebalance days) and cash
    (fraction of equity in cash, including the value of coins that have died).
    """
    close = close.sort_index()
    index = close.index
    raw = close.to_numpy(dtype=float)
    # gaps carry the last close; after a coin's last row the frozen price is cash
    price = close.ffill().to_numpy(dtype=float)
    has_row = ~np.isnan(raw)
    n_days = len(index)
    rows = np.arange(n_days)
    last_pos = np.where(has_row.any(axis=0), n_days - 1 - np.argmax(has_row[::-1], axis=0), -1)
    col_pos = {c: j for j, c in enumerate(close.columns)}

    days = sorted(pd.Timestamp(d) for d in schedule if pd.Timestamp(d) <= index[-1])
    if not days:
        raise ValueError("schedule has no rebalance day within the close index")
    positions = index.get_indexer(days)
    if (positions < 0).any():
        missing = [d for d, p in zip(days, positions) if p < 0]
        raise ValueError(f"rebalance days not in close index: {missing[:3]}")

    first = positions[0]
    equity = np.empty(n_days - first)
    turnover = np.zeros(n_days - first)
    cash_frac = np.empty(n_days - first)

    value = start
    held_cols = np.empty(0, dtype=int)
    held_units = np.empty(0)
    for k, i0 in enumerate(positions):
        i1 = positions[k + 1] if k + 1 < len(positions) else n_days - 1

        alive = last_pos[held_cols] >= i0
        drifted = held_units[alive] * price[i0, held_cols[alive]] / value
        old = dict(zip(held_cols[alive].tolist(), drifted.tolist()))

        w = schedule[days[k]]
        cols = np.array([col_pos.get(s, -1) for s in w.index], dtype=int)
        wts = w.to_numpy(dtype=float)
        ok = cols >= 0
        ok[ok] = has_row[i0, cols[ok]]
        ok &= np.nan_to_num(wts) > 0
        cols, wts = cols[ok], wts[ok]
        if wts.sum() > 0:
            wts = wts / wts.sum()
        new = dict(zip(cols.tolist(), wts.tolist()))

        legs = old.keys() | new.keys()
        tov = sum(abs(new.get(c, 0.0) - old.get(c, 0.0)) for c in legs)
        value *= 1.0 - cost * tov
        t = i0 - first
        turnover[t] = tov
        equity[t] = value
        cash_frac[t] = 1.0 - wts.sum()

        held_cols = cols
        held_units = value * wts / price[i0, cols]
        cash = value * (1.0 - wts.sum())
        if i1 > i0:
            coin_vals = price[i0 + 1 : i1 + 1][:, cols] * held_units
            dead = rows[i0 + 1 : i1 + 1, None] > last_pos[cols]
            path = cash + coin_vals.sum(axis=1)
            equity[t + 1 : i1 - first + 1] = path
            cash_frac[t + 1 : i1 - first + 1] = (cash + (coin_vals * dead).sum(axis=1)) / path
            value = path[-1]

    prev = np.concatenate(([start], equity[:-1]))
    return pd.DataFrame(
        {"equity": equity, "ret": equity / prev - 1.0, "turnover": turnover, "cash": cash_frac},
        index=index[first:],
    )
