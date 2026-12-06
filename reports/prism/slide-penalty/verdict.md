# Steady-slide penalty for the Prism Score: research verdict (6 Dec 2026)

**Recommendation: keep today's weights (Liquidity 30, Volatility 50, Drawdown 10, Tail risk 10).**

All three candidates push the sliding coins down, so bar 3 gets better. But every one of them breaks the portfolio bar: it drops from 3 of 3 tests to 2 or 1. Every one also loses crash AUC in 8 or 9 of the 9 years. None meets the ship rule, which needs "at least as good on bars 1 and 2, and clearly better on bar 3". This is research only. No production code or weight was changed, and any weight change needs the owner's sign-off.

## The problem

A 100-day check found coins in a slow, calm decline climbing to the top of the score. XYO went from 42 to 97 while it fell 33%. Sleepless AI went from 73 to 97 while it fell 36%. A calm slide has low volatility, Volatility carries 50 of the 100 points, and Drawdown carries only 10.

## What was tried (all candidates, nothing else)

| Candidate | Liquidity | Volatility | Drawdown | Tail risk | Trend damage |
|---|---|---|---|---|---|
| today | 30 | 50 | 10 | 10 | – |
| a | 30 | 40 | 10 | 10 | 10 |
| b | 30 | 30 | 10 | 10 | 20 |
| c | 30 | 35 | 25 | 10 | – |

**Trend damage** measures how far below its 90-day high a coin has sat. It averages `drawdown_90` (from `prism.features.price_parts`) over the last 30 days and over the last 180 days, needing 20 and 120 rows, the same as the volatility windows. Each average is ranked per day among rankable coins with `day_pct`. The two ranks are blended 50/50 with `blend`, the same way Drawdown and Volatility are built. A steady slide keeps a coin far below its 90-day high for weeks, so it ranks low. A single crash that recovers ranks less low.

## Setup

- **Panel:** `data/portfolio/panel_fixed_0.5.parquet`, the panel that production's grades equal. Every candidate grades exactly the same coin-days (checked in the code). The grades for today's weights equal `portfolio.data.daily_grades` exactly (asserted).
- **Bar 1:** `prism.evaluate.walk_forward` with `M2Fixed` and `M0Baseline`, test years 2018–2026, and the verdict's win rule (`wins`: beat M0 in at least 6 of 9 years on crash and on death, and be no less stable).
- **Bar 2:** the run2-fixed-rules setup. Cached closes, close ≤ 0 removed, `clean_prices`, cost 0.2%, weekly rebalance from 1 Jan 2018, `bar()` from `portfolio.metrics`. Only the portfolios the bar reads were simulated: P1, B3, C1 and the 200 C2 runs. B3 and C2 depend only on which coins are graded, so they were simulated once and shared.
- **Bar 3:** the last 100 days of data (24 Aug to 1 Dec 2026). A top-30 coin counts as "in a slide" on a day when its close is 20% or more below its close 90 days earlier.
- **Reproduction:** today's weights give exactly the run2 bar (P1 Sharpe 0.336 against B3's 0.286; C1 and P1 max drawdown -94.4% and -91.3%). On bar 1 they give crash AUC 0.689 and death AUC 0.742. The research verdict gave 0.690 and 0.742 on the older `data/prism/panel_0.5` panel.

## Results

### Summary

| Candidate | Bar 1 (wins vs M0; mean AUC crash / death) | Bar 2 (tests passed) | Bar 3: mean top-30 coins in a slide per day | Distinct sliding coins in the top 30 | Last day top 30 in a slide | XYO rank (1 Dec) | Sleepless AI rank (1 Dec) |
|---|---|---|---|---|---|---|---|
| today | 9/9, 9/9; 0.689 / 0.742 | **3 of 3 (yes)** | 2.96 | 30 | 10 | 24 (top 30) | 21 (top 30) |
| a | 9/9, 9/9; 0.686 / 0.749 | 2 of 3 (partly; test 3 fails) | 1.79 | 24 | 10 | 30 (top 30) | 26 (top 30) |
| b | 9/9, 9/9; 0.677 / 0.750 | 2 of 3 (partly; test 3 fails) | 1.42 | 19 | 7 | 40 (out) | 33 (out) |
| c | 9/9, 9/9; 0.677 / 0.750 | 1 of 3 (partly; tests 1 and 3 fail) | 1.49 | 22 | 5 | 36 (out) | 52 (out) |

744 coins were graded on 1 Dec.

### Candidate a (Trend damage 10, from Volatility)

| Bar | today | a | Same or better? |
|---|---|---|---|
| 1. Win rule vs M0 | wins (9/9, 9/9, stable) | wins (9/9, 9/9, stable) | yes |
| 1. Mean AUC crash / death | 0.689 / 0.742 | 0.686 / 0.749 | crash lower (same or better in 1 of 9 years); death higher (8 of 9) |
| 1. Median daily rank change | 0.703 | 0.694 | yes |
| 2. Test 1 (P1 safer, years) | 6: 2018, 2021–2024, 2026 | 6: same years | yes |
| 2. Test 2 (P1 Sharpe vs B3 0.286) | 0.336 | 0.370 | yes |
| 2. Test 3 (C1 worse than P1) | 6 years + whole period | 5 years (2021 lost) + whole period | **no, fails** |
| 3. Mean daily sliders / distinct / last day | 2.96 / 30 / 10 | 1.79 / 24 / 10 | better |
| 3. XYO / Sleepless AI | 24 / 21 | 30 / 26 (both still top 30) | small move |

### Candidate b (Trend damage 20, from Volatility)

| Bar | today | b | Same or better? |
|---|---|---|---|
| 1. Win rule vs M0 | wins | wins (9/9, 9/9, stable) | yes |
| 1. Mean AUC crash / death | 0.689 / 0.742 | 0.677 / 0.750 | crash lower (same or better in 1 of 9 years); death higher (6 of 9) |
| 1. Median daily rank change | 0.703 | 0.681 | yes |
| 2. Test 1 | 6 years | 7 years (adds 2020) | yes |
| 2. Test 2 | 0.336 | 0.398 | yes |
| 2. Test 3 | 6 years + whole period | 6 years, but whole period fails (C1 -92.2% vs P1 -92.5%) | **no, fails** |
| 3. Mean daily sliders / distinct / last day | 2.96 / 30 / 10 | 1.42 / 19 / 7 | clearly better |
| 3. XYO / Sleepless AI | 24 / 21 | 40 / 33 (both out of the top 30) | yes |

### Candidate c (Drawdown 25, Volatility 35, no new part)

| Bar | today | c | Same or better? |
|---|---|---|---|
| 1. Win rule vs M0 | wins | wins (9/9, 9/9, stable) | yes |
| 1. Mean AUC crash / death | 0.689 / 0.742 | 0.677 / 0.750 | crash lower in all 9 years; death higher (8 of 9) |
| 1. Median daily rank change | 0.703 | 1.291 | **ranks move about 1.8 times as much** |
| 2. Test 1 | 6 years | 5 years (2024 lost) | **no, fails** |
| 2. Test 2 | 0.336 | 0.438 | yes |
| 2. Test 3 | 6 years + whole period | 3 years, whole period fails | **no, fails** |
| 3. Mean daily sliders / distinct / last day | 2.96 / 30 / 10 | 1.49 / 22 / 5 | clearly better |
| 3. XYO / Sleepless AI | 24 / 21 | 36 / 52 (both out) | yes |

### Bar 1 by year (AUC)

| Year | crash today | crash a | crash b | crash c | death today | death a | death b | death c |
|---|---|---|---|---|---|---|---|---|
| 2018 | 0.636 | 0.629 | 0.619 | 0.626 | 0.777 | 0.796 | 0.806 | 0.803 |
| 2019 | 0.669 | 0.667 | 0.659 | 0.661 | 0.848 | 0.847 | 0.837 | 0.848 |
| 2020 | 0.697 | 0.692 | 0.681 | 0.681 | 0.821 | 0.827 | 0.826 | 0.823 |
| 2021 | 0.685 | 0.685 | 0.680 | 0.674 | 0.715 | 0.729 | 0.738 | 0.725 |
| 2022 | 0.690 | 0.694 | 0.693 | 0.689 | 0.753 | 0.754 | 0.747 | 0.753 |
| 2023 | 0.727 | 0.725 | 0.718 | 0.713 | 0.737 | 0.737 | 0.731 | 0.739 |
| 2024 | 0.715 | 0.715 | 0.711 | 0.707 | 0.710 | 0.717 | 0.719 | 0.715 |
| 2025 | 0.681 | 0.674 | 0.661 | 0.663 | 0.699 | 0.712 | 0.721 | 0.717 |
| 2026 | 0.702 | 0.692 | 0.672 | 0.675 | 0.617 | 0.620 | 0.620 | 0.630 |

M0's means are 0.477 for crash and 0.507 for death.

### Bar 2, whole period with cost

| Candidate | P1 CAGR | P1 vol | P1 Sharpe | P1 max DD | C1 max DD |
|---|---|---|---|---|---|
| today | 0.7% | 63.4% | 0.34 | -91.3% | -94.4% |
| a | 2.7% | 64.2% | 0.37 | -91.4% | -92.7% |
| b | 4.5% | 64.6% | 0.40 | -92.5% | -92.2% |
| c | 7.0% | 65.2% | 0.44 | -92.3% | -90.8% |

B3's Sharpe is 0.29 in every run.

## Reading the results

- **The penalty does what it says on bar 3.** b and c halve the daily count of sliding coins in the top 30, and both push XYO and Sleepless AI out of it. a moves them only a few places.
- **The price is crash prediction.** Every candidate's crash AUC falls in 8 or 9 of the 9 years, while death AUC rises. Volatility is the best single part for crash (0.708 alone, from the research verdict), and every candidate takes points from it.
- **The portfolio bar fails on test 3.** P1 (top 25) gets a better Sharpe in every candidate. But C1 (bottom 25) stops being clearly worse: its drawdown improves more than P1's does, because the penalty fills the bottom with coins that have already fallen and then partly bounce. The bar says C1's drawdown must be worse than P1's in 6 of 9 years and over the whole period. a loses one year, and b and c lose the whole-period comparison.
- **Candidate c also makes ranks jumpy** (median daily rank change 1.29 against 0.70), and it loses a test-1 year.

## Concerns and limits

- **The slide check counts the whole market's fall.** Bitcoin fell 23% and Ethereum 30% over the last 90 days. So bitcoin, ethereum and solana count as "in a slide" on the last day under every candidate. A check that measured each coin against the market (for example, against bitcoin's fall) would separate a coin's own slide from a market-wide one. It was not run, so as not to add a candidate definition after seeing results.
- **Trend damage is one reading of the brief.** "Fall from the 90-day high, blended 30/180" was built as the 30-day and 180-day average of the fall from the 90-day high. Other readings, such as the plain 90-day drawdown or the 30- and 180-day price change, were not tried.
- **The new part goes through the existing `grade()`**: its name is added to `PART_NAMES` only inside a `with` block in the research script. Shipping it for real would need a proper change to `part_ranks` and the production job.
- **Bar 1's "at least as good" is a judgement call.** All candidates pass the formal win rule against M0 (9 of 9). Against today's weights they trade about 0.003–0.012 of crash AUC for about 0.007–0.009 of death AUC. That is not "at least as good" on crash, but no candidate is recommended either way, because bar 2 fails.
- **Bar 2 simulated only P1, B3, C1 and C2**, the portfolios the bar reads. P2, P3 and P4 were not re-run.
- **One window, one moment.** Bar 3 rests on a single 100-day window that ends in a market-wide fall. There is no test of whether slide coins in the top 30 went on to do worse.
- All of these weights were chosen after the 100-day check was seen. If any is taken further, it needs the same caveat and a forward shadow run.

## Files and runtimes

- Code: `prism/slide_penalty.py` (run with `.venv-prism/bin/python -m prism.slide_penalty`).
- Outputs: `reports/prism/slide-penalty/results.json`, `bar1_walkforward.csv` and `bar2_year_table.csv`.
- Cache: `data/prism_slide/drawdown_90.parquet` (not committed).

| Step | Seconds |
|---|---|
| drawdown_90 from price_parts (first run, then cached) | 79 |
| Panel + Trend damage | 6 |
| Grades, 4 candidates | 11 |
| Bar 1 walk-forward (M0 + 4 candidates, 9 years) | 1,064 |
| Clean prices | 10 |
| Bar 2: B3 + 200 C2 (shared) | 567 |
| Bar 2: P1 + C1 per candidate | 6 each |
| Bar 3 | 2 |
| **Total** | **2,305 (about 38 min)** |
