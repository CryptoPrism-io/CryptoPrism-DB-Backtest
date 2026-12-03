"""Research run: every CSV in reports/prism/ is written here.

Steps: blend choice (fit years 2014-2017 only), M0-M5 walk-forward over 2018-2026 with
M2 at the owner's weights, single parts, M3 weights per year, M5 flag share, wins() in both
versions, death by cause, coverage, and the highest-volume kept slugs.
Nothing is tuned on 2018+.
"""
import json
import time
import traceback

import pandas as pd

from prism.evaluate import wins
from prism.evaluate import walk_forward
from prism.grade import PART_NAMES
from prism.methods import M0Baseline, M1Equal, M2Fixed, M3Logistic, M4Boosted, M5Survival, design_matrix
from prism.research import (
    coverage_by_year, death_by_cause, graded_mask, load_ohlcv, load_panel, top_by_volume, wins_since,
)

OUT = "reports/prism"
TEST_YEARS = range(2018, 2027)
FIT_YEARS = range(2014, 2018)
# The owner's M2 weights (owner gate, 3 Dec 2026; R23: kept as set). Unlisted parts weigh 0.
OWNER_WEIGHTS = {"Liquidity": 45, "Volatility": 35, "Drawdown": 10, "Tail risk": 10}


def owner_m2() -> M2Fixed:
    return M2Fixed({p: float(OWNER_WEIGHTS.get(p, 0)) for p in PART_NAMES})


def run_each(panel, make, years, failures, name):
    """One walk_forward call per year so a failing (method, year) is recorded and skipped."""
    rows, kept = [], {}
    for y in years:
        m = make()
        if name:
            m.name = name
        t = time.time()
        try:
            rows.append(walk_forward(panel, [m], years=[y]))
            kept[y] = m
        except Exception as e:  # recorded, not patched
            failures.append({"method": m.name, "year": y, "error": f"{type(e).__name__}: {e}"})
            traceback.print_exc()
        print(m.name, y, round(time.time() - t, 1), "s", flush=True)
    return (pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()), kept


def wins_table(results: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for m in ("M1", "M2", "M3", "M4", "M5"):
        a = wins(results, m)
        b = wins_since(results, m, 2019, 5)
        rows.append({"method": m, **{f"all_{k}": v for k, v in a.items()}, **{f"2019+_{k}": v for k, v in b.items()}})
    return pd.DataFrame(rows)


def ungraded_reasons(panel: pd.DataFrame) -> pd.DataFrame:
    """Per year, rows by the first failing gradability check (as grade() reports it)."""
    ex = panel["excluded"].astype(bool)
    thin = ~ex & panel["too_thin"].astype(bool)
    new = ~ex & ~thin & panel["too_new"].astype(bool)
    ok = graded_mask(panel)
    core = ~ex & ~thin & ~new & ~ok
    year = panel["date"].dt.year
    out = pd.DataFrame({"rows": year.value_counts().sort_index(), "graded": ok.groupby(year).sum(),
                        "pegged": ex.groupby(year).sum(), "too_thin": thin.groupby(year).sum(),
                        "too_new": new.groupby(year).sum(), "core_missing": core.groupby(year).sum()})
    out.index.name = "year"
    return out


def main():
    failures, runtimes = [], {}
    # Blend ratio on fit years only
    blend = {}
    for ls in (0.5, 0.67, 0.8):
        res, _ = run_each(load_panel(ls), M1Equal, FIT_YEARS, failures, None)
        blend[ls] = float(res["auc_crash"].mean())
        print("blend", ls, blend[ls], flush=True)
    chosen = max(blend, key=blend.get)
    json.dump({"blend_mean_auc_crash_2014_2017": {str(k): v for k, v in blend.items()}, "chosen": chosen},
              open(f"{OUT}/blend_choice.json", "w"), indent=1)
    panel = load_panel(chosen)

    # Coverage and the R19 death split (graded rows)
    cov = coverage_by_year(panel)
    cov["coins"].join(ungraded_reasons(panel)).to_csv(f"{OUT}/coverage_coins.csv")
    cov["presence"].to_csv(f"{OUT}/coverage_presence.csv")
    cov["label_shares"].to_csv(f"{OUT}/coverage_label_shares.csv")
    death_by_cause(panel).to_csv(f"{OUT}/death_by_cause.csv")
    top_by_volume(load_ohlcv(), panel)["kept"].to_csv(f"{OUT}/top_volume_kept.csv")

    # Methods
    allres, w3, m5info = [], [], []
    for make in (M0Baseline, M1Equal, owner_m2, M3Logistic, M4Boosted, M5Survival):
        label = getattr(make, "__name__", str(make))
        t = time.time()
        res, kept = run_each(panel, make, TEST_YEARS, failures, None)
        runtimes[label] = time.time() - t
        allres.append(res)
        for y, m in kept.items():
            if isinstance(m, M3Logistic):
                w3.append({"year": y, "fallback_equal": m.fallback_equal, **m.weights})
            if isinstance(m, M5Survival):
                test = panel[panel["date"].dt.year == y]
                test = test[graded_mask(test)]
                test = test.sample(min(20000, len(test)), random_state=0)
                X = design_matrix(test)[m.columns]
                mass = (m.cph.params_.abs() * X.std()).dropna()
                flag = mass[[c for c in mass.index if c.endswith(" missing")]].sum()
                m5info.append({"year": y, "flag_share_of_coef_x_std": float(flag / mass.sum()),
                               **{f"coef {k}": v for k, v in m.cph.params_.items()}})
    results = pd.concat(allres, ignore_index=True)
    results.to_csv(f"{OUT}/walkforward_all.csv", index=False)
    results[results["method"] != "M2"].to_csv(f"{OUT}/walkforward_m0_m5.csv", index=False)
    wins_table(results).to_csv(f"{OUT}/wins.csv", index=False)
    pd.DataFrame(w3).to_csv(f"{OUT}/m3_weights_by_year.csv", index=False)
    pd.DataFrame(m5info).to_csv(f"{OUT}/m5_flag_share_by_year.csv", index=False)

    # Single parts. Zero weights keep every part in the presence check.
    singles = []
    for p in PART_NAMES:
        t = time.time()
        res, _ = run_each(panel, lambda p=p: M2Fixed({q: float(q == p) for q in PART_NAMES}), TEST_YEARS, failures, p)
        runtimes[f"single:{p}"] = time.time() - t
        singles.append(res)
    pd.concat(singles, ignore_index=True).to_csv(f"{OUT}/walkforward_single_parts.csv", index=False)
    json.dump({"runtimes_s": runtimes, "failures": failures}, open(f"{OUT}/run_log.json", "w"), indent=1)
    print("DONE", chosen, failures)


if __name__ == "__main__":
    main()
