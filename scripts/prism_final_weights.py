"""One measurement: the owner's final weights (30/50/10/10) through the same walk-forward. No tuning."""
import sys, time
import pandas as pd
sys.path.insert(0, ".")
from prism.grade import PART_NAMES
from prism.methods import M2Fixed
from prism.evaluate import walk_forward, wins

panel = pd.read_parquet("data/prism/panel_0.5.parquet")
w = {"Liquidity": 30, "Volatility": 50, "Drawdown": 10, "Tail risk": 10}
m = M2Fixed({p: float(w.get(p, 0)) for p in PART_NAMES})
t = time.time()
r = walk_forward(panel, [m], years=range(2018, 2027))
r["method"] = "M2final"
allr = pd.read_csv("reports/prism/walkforward_all.csv")
both = pd.concat([allr, r], ignore_index=True)
cols = ["auc_crash", "auc_death", "median_daily_rank_change", "crash_rate_bottom", "crash_rate_top", "death_rate_bottom", "death_rate_top"]
print(both[both.method.isin(["M0", "M2", "M3", "M2final"])].groupby("method")[cols].mean().round(3).to_string())
print(r.set_index("year")[["auc_crash", "auc_death"]].round(3).join(allr[allr.method == "M3"].set_index("year")[["auc_crash", "auc_death"]].round(3), rsuffix="_M3").to_string())
print("wins vs M0:", wins(both, "M2final", baseline="M0"))
r.to_csv("reports/prism/walkforward_m2_final_30_50_10_10.csv", index=False)
print("seconds", round(time.time() - t))
