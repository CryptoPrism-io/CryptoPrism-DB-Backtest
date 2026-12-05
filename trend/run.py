"""Research run for the rebuilt DMV reads: `.venv-prism/bin/python -m trend.run`.

Writes reports/trend/{choices,year_table,verdict,checks}. long_share and the `strong` cuts are
chosen on 2014-2017 only; nothing is tuned on the test years 2018-2026.

Features, the graded set, labels and reads are cached under data/trend/. Each cache file name
carries a hash of the trend source files it depends on, so a code change rebuilds it.
`--fresh` deletes the cache first. `--skip-day` writes only reports/trend/skip_day_check.csv
(see `skip_day_check`); it leaves the official outputs alone.
"""
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

from prism.research import load_ohlcv
from trend.direction import choose_strong, direction
from trend.evaluate import HORIZONS, READS, SIMPLICITY, _daily_spearman, year_table, verdict
from trend.features import window_features
from trend.labels import forward_labels, skip_day_labels
from trend.reads import READ_COLS, graded_for_trend, reads

PANEL = Path("data/prism/panel_0.5.parquet")
CACHE = Path("data/trend")
OUT = Path("reports/trend")
LONG_SHARES = (0.5, 0.67, 0.8)
FIT_YEARS = [2014, 2015, 2016, 2017]
TEST_YEARS = list(range(2018, 2027))
MIN_TEST_COINS = 150
WORST_DAYS = 20
WORDS = ["Strong uptrend", "Uptrend", "Sideways", "Downtrend", "Strong downtrend"]
DMV_VS_PLAIN = {
    "trend": ("base_dmv_momentum", "base_return"),
    "rar": ("base_dmv_valuation", "base_return"),
    "quality": ("base_dmv_durability", "base_vol"),
}
_T0 = time.time()


def log(msg: str) -> None:
    print(f"[{time.time() - _T0:7.1f}s] {msg}", flush=True)


def _src_hash(*modules: str) -> str:
    h = hashlib.sha256()
    for m in modules:
        h.update(Path(f"trend/{m}.py").read_bytes())
    return h.hexdigest()[:10]


def _cached(name: str, deps: tuple[str, ...], build) -> pd.DataFrame:
    path = CACHE / f"{name}_{_src_hash(*deps)}.parquet"
    if path.exists():
        log(f"cache hit {path}")
        return pd.read_parquet(path)
    t = time.time()
    df = build()
    CACHE.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    log(f"built {path} in {time.time() - t:.1f}s")
    return df


def _year(df: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(df["date"]).dt.year


def load_inputs():
    ohlcv = load_ohlcv()
    ohlcv["date"] = pd.to_datetime(ohlcv["date"])
    as_of = ohlcv["date"].max()
    panel = pd.read_parquet(PANEL)
    log(f"ohlcv {len(ohlcv):,} rows to {as_of.date()}; panel {len(panel):,} rows")

    graded_df = _cached("graded", ("reads",), lambda: panel[["slug", "date"]].assign(
        graded=graded_for_trend(panel, ohlcv).to_numpy(bool)))
    features = _cached("features", ("features",), lambda: window_features(ohlcv))
    labels = _cached("labels", ("labels", "reads"), lambda: forward_labels(ohlcv, graded_df, as_of))

    g = features[["slug", "date"]].merge(graded_df, on=["slug", "date"], how="left")
    graded = pd.Series(g["graded"].astype("boolean").fillna(False).to_numpy(bool), index=features.index)
    dmv = panel[["slug", "date", "Durability", "Momentum", "Risk-adjusted return"]]
    return ohlcv, as_of, features, graded, graded_df, dmv, labels


def reads_for(features, graded, dmv, long_share) -> pd.DataFrame:
    return _cached(f"reads_{long_share}", ("features", "reads", "labels"),
                   lambda: reads(features, graded, dmv, long_share))


def simplest_score(table: pd.DataFrame) -> dict[str, float]:
    """Mean over both horizons of each read's simplest candidate's mean yearly Spearman."""
    out = {}
    for read, order in SIMPLICITY.items():
        t = table[(table["read"] == read) & (table["column"] == order[0])]
        out[read] = float(np.mean([t.loc[t["horizon"] == h, "spearman"].mean() for h in HORIZONS]))
    return out


def choose_long_share(features, graded, dmv, labels) -> dict:
    scores = {}
    for ls in LONG_SHARES:
        t = year_table(reads_for(features, graded, dmv, ls), labels, FIT_YEARS)
        scores[ls] = simplest_score(t)
        log(f"long_share {ls}: {scores[ls]}")
    per_read = {read: max(LONG_SHARES, key=lambda ls: scores[ls][read]) for read in READS}
    summed = {ls: sum(scores[ls].values()) for ls in LONG_SHARES}
    if len(set(per_read.values())) == 1:
        chosen, rule = next(iter(per_read.values())), "all three reads pick it"
    else:
        chosen, rule = max(LONG_SHARES, key=summed.get), "reads disagree; highest summed score"
    return {
        "fit_years": FIT_YEARS,
        "simplest_candidate": {r: o[0] for r, o in SIMPLICITY.items()},
        "score": {str(ls): scores[ls] for ls in LONG_SHARES},
        "summed_score": {str(ls): summed[ls] for ls in LONG_SHARES},
        "pick_per_read": per_read,
        "long_share": chosen,
        "rule": rule,
    }


def coverage(features, graded, chosen_reads, table) -> dict:
    year = _year(features)
    coins = features.loc[graded, "slug"].groupby(year[graded]).nunique()
    rows = graded.groupby(year).sum()
    present = chosen_reads.loc[graded.to_numpy(), READ_COLS].notna().groupby(year[graded].to_numpy()).mean()
    common = (table[table["column"] == table.groupby("read")["column"].transform("first")]
              .pivot_table(index="year", columns=["read", "horizon"], values="n_coin_days"))
    common.columns = [f"{r}_{h}" for r, h in common.columns]
    thin = [int(y) for y in TEST_YEARS if coins.get(y, 0) < MIN_TEST_COINS]
    return {
        "graded_coins": {int(k): int(v) for k, v in coins.items()},
        "graded_rows": {int(k): int(v) for k, v in rows.items()},
        "present_share": {int(y): {c: round(float(v), 4) for c, v in r.items()} for y, r in present.iterrows()},
        "common_coin_days": {int(y): {c: int(v) for c, v in r.items()} for y, r in common.iterrows()},
        "test_years_under_150_coins": thin,
    }


def dmv_vs_plain(table: pd.DataFrame) -> dict:
    out = {}
    for read, (old, plain) in DMV_VS_PLAIN.items():
        t = table[table["read"] == read]
        per_h = {}
        for h in HORIZONS:
            a = t[(t["column"] == old) & (t["horizon"] == h)].set_index("year")["spearman"]
            b = t[(t["column"] == plain) & (t["horizon"] == h)].set_index("year")["spearman"]
            both = pd.concat([a, b], axis=1, join="inner").dropna()
            per_h[h] = {
                "years_old_beats_plain": int((both.iloc[:, 0] > both.iloc[:, 1]).sum()),
                "years": int(len(both)),
                f"mean_{old}": float(a.mean()),
                f"mean_{plain}": float(b.mean()),
            }
        out[read] = {"old": old, "plain": plain, "by_horizon": per_h}
    return out


def direction_check(ohlcv, features, graded, long_share, strong) -> dict:
    g = features.loc[graded, ["slug", "date"]].copy()
    g["word"] = direction(features.loc[graded], long_share, strong).to_numpy()
    year = _year(g)
    share = (g.dropna(subset=["word"]).groupby(year)["word"].value_counts(normalize=True)
             .unstack(fill_value=0.0).reindex(columns=WORDS, fill_value=0.0))
    n_words = g["word"].notna().groupby(year).sum()

    px = ohlcv.loc[ohlcv["close"] > 0, ["slug", "date", "close"]]
    px = px.sort_values(["slug", "date"]).drop_duplicates(["slug", "date"], keep="last")
    step = (px["slug"] == px["slug"].shift()) & px["date"].diff().eq(pd.Timedelta(days=1))
    px["ret_1d"] = (px["close"] / px["close"].shift() - 1).where(step)
    g = g.merge(px[["slug", "date", "ret_1d"]], on=["slug", "date"], how="left")
    test = g[_year(g).isin(TEST_YEARS)]
    med = test.groupby("date")["ret_1d"].median().dropna()
    worst = med.nsmallest(WORST_DAYS)
    words = test[test["date"].isin(worst.index)].dropna(subset=["word"])
    down = words["word"].isin(["Downtrend", "Strong downtrend"]).groupby(words["date"]).agg(["mean", "size"])
    all_days = test.dropna(subset=["word"])
    base_down = float(all_days["word"].isin(["Downtrend", "Strong downtrend"]).mean())
    worst_rows = [
        {"date": str(d.date()), "median_ret_1d": round(float(worst[d]), 4),
         "down_share": round(float(down.loc[d, "mean"]), 4), "n_coins": int(down.loc[d, "size"])}
        for d in worst.index
    ]
    return {
        "share_by_year": {int(y): {w: round(float(v), 4) for w, v in r.items()} for y, r in share.iterrows()},
        "n_words_by_year": {int(k): int(v) for k, v in n_words.items()},
        "worst_days": worst_rows,
        "worst_days_down_share_mean": float(np.mean([r["down_share"] for r in worst_rows])),
        "worst_days_with_majority_down": int(sum(r["down_share"] > 0.5 for r in worst_rows)),
        "all_test_days_down_share": base_down,
    }


SKIP_COLUMNS = ["base_return", "trend_a", "trend_b", "rar_c",
                "base_dmv_momentum", "base_dmv_valuation", "base_dmv_durability"]
SKIP_LABELS = {"fwd_rel_14": "label_14", "skip_rel_14": "skip_14",
               "fwd_rel_28": "label_28", "skip_rel_28": "skip_28", "rel_1d": "one_day"}


def skip_day_check(chosen, labels, skip, years) -> pd.DataFrame:
    """Per-year mean daily Spearman of each SKIP_COLUMNS read against the official label, the
    label that skips day 1, and the 1-day return alone. Every cell uses the same coin-days: rows
    where all SKIP_COLUMNS and all five labels are known."""
    df = chosen.merge(labels[["slug", "date", "fwd_rel_14", "fwd_rel_28"]], on=["slug", "date"])
    df = df.merge(skip, on=["slug", "date"])
    df = df[df["date"].dt.year.isin(years)].dropna(subset=[*SKIP_COLUMNS, *SKIP_LABELS])
    rows = []
    for col in SKIP_COLUMNS:
        for lab, name in SKIP_LABELS.items():
            rho = _daily_spearman(df["date"], df[col], df[lab])
            for y, v in rho.groupby(rho.index.year).mean().items():
                rows.append({"column": col, "label": name, "year": int(y), "spearman": float(v)})
    return pd.DataFrame(rows)


def run_skip_day() -> None:
    ohlcv, as_of, features, graded, graded_df, dmv, labels = load_inputs()
    ls = json.loads((OUT / "choices.json").read_text())["long_share"]
    chosen = reads_for(features, graded, dmv, ls)
    skip = skip_day_labels(ohlcv, graded_df, as_of)
    t = skip_day_check(chosen, labels, skip, TEST_YEARS)
    t.to_csv(OUT / "skip_day_check.csv", index=False)
    summary = t.groupby(["column", "label"])["spearman"].agg(
        mean="mean", negative_years=lambda s: int((s < 0).sum()), years="size")
    print(summary.unstack("label").round(4).to_string())
    log("skip_day_check.csv written")


def _json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, default=lambda o: o.item() if hasattr(o, "item") else str(o)) + "\n")


def main(argv: list[str]) -> None:
    if "--fresh" in argv and CACHE.exists():
        shutil.rmtree(CACHE)
    if "--skip-day" in argv:
        run_skip_day()
        return
    OUT.mkdir(parents=True, exist_ok=True)
    ohlcv, as_of, features, graded, _, dmv, labels = load_inputs()

    choices = choose_long_share(features, graded, dmv, labels)
    ls = choices["long_share"]
    strong = choose_strong(features[graded.to_numpy()], ls, FIT_YEARS)
    choices["strong"] = {
        "up_return_cut": strong[0], "up_slope_cut": strong[1],
        "down_return_cut": strong[2], "down_slope_cut": strong[3],
        "rule": "80th percentile of blended return and slope among rows where both are > 0 (up), "
                "and of |return| and |slope| where both are < 0 (down); graded rows 2014-2017",
    }
    log(f"long_share {ls} ({choices['rule']}); strong {strong}")
    _json(OUT / "choices.json", choices)

    chosen = reads_for(features, graded, dmv, ls)
    table = year_table(chosen, labels, TEST_YEARS)
    table.to_csv(OUT / "year_table.csv", index=False)
    v = verdict(table)
    _json(OUT / "verdict.json", v)
    log("year_table and verdict written")

    checks = {
        "as_of": str(as_of.date()),
        "long_share": ls,
        "coverage": coverage(features, graded, chosen, table),
        "dmv_vs_plain": dmv_vs_plain(table),
        "direction": direction_check(ohlcv, features, graded, ls, strong),
    }
    _json(OUT / "checks.json", checks)

    cov = checks["coverage"]
    print("\nGraded coins per year:", cov["graded_coins"])
    print("Test years under 150 coins:", cov["test_years_under_150_coins"] or "none")
    print("Common coin-days per read per year:\n", pd.DataFrame(cov["common_coin_days"]).T.to_string())
    print("Share present (graded rows):\n", pd.DataFrame(cov["present_share"]).T.round(3).to_string())
    for read, r in v.items():
        print(f"\n{read}: chosen {r['chosen']} fallback={r['fallback']} winners={r['winners']}")
        for c, d in r["detail"].items():
            print(f"  {c}: {d}")
    log("done")


if __name__ == "__main__":
    main(sys.argv[1:])
