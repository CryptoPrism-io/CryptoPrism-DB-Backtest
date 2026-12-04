"""Latest-day grades with the owner's final weights (30/50/10/10): counts, bands, top and bottom, majors."""
import sys
import pandas as pd
sys.path.insert(0, ".")
from prism.grade import grade

W = {"Liquidity": 30, "Volatility": 50, "Drawdown": 10, "Tail risk": 10}
panel = pd.read_parquet("data/prism/panel_0.5.parquet")
day = panel[panel["date"] == panel["date"].max()].reset_index(drop=True)
g = grade(day, W)
ok = g[g["status"] == "graded"].sort_values("grade", ascending=False)
bands = pd.cut(ok["grade"], [-0.001, 39.999, 69.999, 100], labels=["0-39", "40-69", "70-100"]).value_counts(normalize=True)
print("date", day["date"].max().date(), "rows", len(g), "graded", len(ok))
print(g["status"].value_counts().to_dict())
print("band shares", (bands.reindex(["0-39", "40-69", "70-100"]) * 100).round(1).to_dict())
print("top 15", [(s, round(v, 1)) for s, v in zip(ok["slug"].head(15), ok["grade"].head(15))])
print("bottom 10", [(s, round(v, 1)) for s, v in zip(ok["slug"].tail(10), ok["grade"].tail(10))])
for s in ["bitcoin", "ethereum", "solana", "bnb", "xrp", "dogecoin"]:
    r = g[g["slug"] == s]
    print(s, r[["grade", "status", "reason"]].to_dict("records"))
ok.to_csv("reports/prism/latest_day_final_weights.csv", index=False)
