"""Research run: blend choice (fit years), M0-M5 walk-forward, single parts, M3 weights, M5 flag share."""
import json
import time
import traceback

import pandas as pd

from prism.evaluate import walk_forward
from prism.grade import PART_NAMES
from prism.methods import M0Baseline, M1Equal, M2Fixed, M3Logistic, M4Boosted, M5Survival, design_matrix
from prism.research import load_panel

OUT = "reports/prism"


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


def singles_only(chosen=0.8):
    """Single-part runs alone. Zero weights keep every part in the core-rule presence check."""
    failures = []
    panel = load_panel(chosen)
    out = []
    for p in PART_NAMES:
        res, _ = run_each(panel, lambda p=p: M2Fixed({q: float(q == p) for q in PART_NAMES}), range(2018, 2027), failures, p)
        out.append(res)
    pd.concat(out, ignore_index=True).to_csv(f"{OUT}/walkforward_single_parts.csv", index=False)
    print("DONE singles", failures)


def main():
    failures, runtimes = [], {}
    # Step 2: blend ratio on fit years only
    blend = {}
    for ls in (0.5, 0.67, 0.8):
        res, _ = run_each(load_panel(ls), M1Equal, range(2014, 2018), failures, None)
        blend[ls] = float(res["auc_crash"].mean())
        print("blend", ls, blend[ls], flush=True)
    chosen = max(blend, key=blend.get)
    json.dump({"blend_mean_auc_crash_2014_2017": {str(k): v for k, v in blend.items()}, "chosen": chosen},
              open(f"{OUT}/blend_choice.json", "w"), indent=1)
    panel = load_panel(chosen)
    years = range(2018, 2027)
    # Step 3
    allres, w3, m5info = [], [], []
    for make in (M0Baseline, M1Equal, M3Logistic, M4Boosted, M5Survival):
        t = time.time()
        res, kept = run_each(panel, make, years, failures, None)
        runtimes[make.__name__] = time.time() - t
        allres.append(res)
        for y, m in kept.items():
            if isinstance(m, M3Logistic):
                w3.append({"year": y, "fallback_equal": m.fallback_equal, **m.weights})
            if isinstance(m, M5Survival):
                test = panel[panel["date"].dt.year == y]
                test = test[~test["excluded"]].sample(min(20000, len(test)), random_state=0)
                X = design_matrix(test)[m.columns]
                mass = (m.cph.params_.abs() * X.std()).dropna()
                flag = mass[[c for c in mass.index if c.endswith(" missing")]].sum()
                m5info.append({"year": y, "flag_share_of_coef_x_std": float(flag / mass.sum()),
                               **{f"coef {k}": v for k, v in m.cph.params_.items()}})
    pd.concat(allres, ignore_index=True).to_csv(f"{OUT}/walkforward_m0_m5.csv", index=False)
    pd.DataFrame(w3).to_csv(f"{OUT}/m3_weights_by_year.csv", index=False)
    pd.DataFrame(m5info).to_csv(f"{OUT}/m5_flag_share_by_year.csv", index=False)
    # Step 4 prep: single parts
    singles = []
    for p in PART_NAMES:
        t = time.time()
        res, _ = run_each(panel, lambda p=p: M2Fixed({q: float(q == p) for q in PART_NAMES}), years, failures, p)
        runtimes[f"single:{p}"] = time.time() - t
        singles.append(res)
    pd.concat(singles, ignore_index=True).to_csv(f"{OUT}/walkforward_single_parts.csv", index=False)
    json.dump({"runtimes_s": runtimes, "failures": failures}, open(f"{OUT}/run_log.json", "w"), indent=1)
    print("DONE", chosen, failures)


if __name__ == "__main__":
    import sys
    singles_only() if "singles" in sys.argv else main()
