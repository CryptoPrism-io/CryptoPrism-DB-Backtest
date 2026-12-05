"""P3: walk-forward genetic algorithm weights over P1's weekly picks (max in-sample Sharpe)."""
import numpy as np
import pandas as pd

from portfolio.strategies import p1_picks

CAP = 0.15
WINDOW_DAYS = 180
MIN_COIN_DAYS = 120
MIN_COMPLETE_DAYS = 60
MIN_COINS = 7
ANN = np.sqrt(365)

TOURNAMENT = 3
ELITE = 2
MUT_RATE = 0.2
MUT_SIGMA = 0.03


def project(w: np.ndarray, cap: float = CAP) -> np.ndarray:
    """Row-wise: clip to [0, cap], renormalise, repeat until every weight is <= cap."""
    w = np.clip(np.atleast_2d(np.asarray(w, dtype=float)), 0.0, None)
    # clip/renormalise never revives a zero weight, so a row with too few positive weights could
    # never satisfy the cap; seed its zeros with a tiny mass that renormalising then grows.
    short = ((w > 0).sum(axis=1) * cap < 1)[:, None]
    w = np.where(short & (w == 0), 1e-9, w)
    for _ in range(100_000):
        w = np.clip(w, 0.0, cap)
        s = w.sum(axis=1, keepdims=True)
        w = np.where(s > 0, w / np.where(s > 0, s, 1), 1.0 / w.shape[1])
        if w.max() <= cap + 1e-12:
            return w
    raise RuntimeError("projection did not converge")


def _fitness(r: np.ndarray, pop: np.ndarray) -> np.ndarray:
    port = r @ pop.T  # days x individuals
    sd = port.std(axis=0, ddof=1)
    mu = port.mean(axis=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        f = mu / sd * ANN
    return np.where(sd > 1e-15, f, -np.inf)


def ga_weights(returns: pd.DataFrame, cap=CAP, seed=42, pop=60, gens=40) -> tuple[pd.Series, float]:
    r = returns.to_numpy(dtype=float)
    n = r.shape[1]
    rng = np.random.default_rng(seed)
    P = project(np.vstack([np.full(n, 1.0 / n), rng.dirichlet(np.ones(n), pop - 1)]), cap)
    f = _fitness(r, P)
    for _ in range(gens):
        order = np.argsort(-f, kind="stable")
        elite = P[order[:ELITE]]
        k = pop - ELITE
        cand = rng.integers(0, pop, (2, k, TOURNAMENT))
        parents = cand[np.arange(2)[:, None], np.arange(k)[None, :], np.argmax(f[cand], axis=2)]
        a = rng.uniform(-0.25, 1.25, (k, 1))  # BLX-style blend, slightly beyond the parents
        child = a * P[parents[0]] + (1 - a) * P[parents[1]]
        child += (rng.random((k, n)) < MUT_RATE) * rng.normal(0, MUT_SIGMA, (k, n))
        P = np.vstack([elite, project(child, cap)])
        f = _fitness(r, P)
    best = int(np.argmax(f))
    return pd.Series(P[best], index=returns.columns), float(f[best])


def _equal(slugs) -> pd.Series:
    return pd.Series(1.0 / len(slugs), index=list(slugs))


def p3(days, grades, close, seed=42) -> tuple[dict, pd.DataFrame]:
    rets = close.pct_change(fill_method=None)
    schedule, log = {}, []
    for t in days:
        t = pd.Timestamp(t)
        picks = p1_picks(grades, t)
        if not picks:
            continue
        win = rets.loc[t - pd.Timedelta(WINDOW_DAYS - 1, "D"): t].reindex(columns=picks)
        win = win.loc[:, win.notna().sum() >= MIN_COIN_DAYS].dropna()
        if win.shape[1] < MIN_COINS or len(win) < MIN_COMPLETE_DAYS:
            schedule[t] = _equal(picks)
            log.append((t, np.nan, len(picks), True))
            continue
        w, sharpe = ga_weights(win, seed=seed)
        schedule[t] = w
        log.append((t, sharpe, win.shape[1], False))
    fit_log = pd.DataFrame(log, columns=["date", "in_sample_sharpe", "n_coins", "fallback"])
    return schedule, fit_log
