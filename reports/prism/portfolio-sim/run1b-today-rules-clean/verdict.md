# Prism Score portfolio backtest: run1b-today-rules-clean

**Does the Prism Score make sense on today's rules: yes.** It passes 3 of 3 tests (test1, test2, test3).

Test period: 1 Jan 2018 to 1 Dec 2026, rebalanced every 7 days. Costs 0.2% of turnover (0.1% fee + 0.1% slippage). 2026 is partial (to 1 Dec).

## The bar (fixed before any result)

1. P1 has a smaller max drawdown AND lower volatility than both B3 and C2's median in ≥ 6 of 9 test years;
2. P1's whole-period Sharpe ≥ B3's;
3. C1's max drawdown is worse than P1's in ≥ 6 of 9 years AND over the whole period.

3 passes = yes, 1–2 = partly, 0 = no. Bar tests use the with-cost results.

## Test 1: P1 safer than B3 and the C2 median, year by year

Result: **pass**. P1 passed 6 of 9 years (2018, 2021, 2022, 2023, 2024, 2026). Failed: 2019, 2020, 2025. It needs 6. 2026 is partial but counts as a test year.

| Year | P1 max DD | B3 max DD | C2 med max DD | P1 vol | B3 vol | C2 med vol | Pass |
|---|---|---|---|---|---|---|---|
| 2018 | -91.2% | -93.2% | -93.9% | 104.2% | 108.3% | 114.6% | yes |
| 2019 | -63.7% | -64.2% | -59.4% | 68.1% | 73.4% | 67.9% | no |
| 2020 | -58.6% | -62.8% | -58.0% | 71.3% | 90.9% | 86.3% | no |
| 2021 | -50.0% | -62.8% | -64.9% | 83.1% | 104.8% | 105.7% | yes |
| 2022 | -65.9% | -76.9% | -81.4% | 53.5% | 81.9% | 74.5% | yes |
| 2023 | -18.5% | -31.9% | -49.8% | 31.8% | 50.1% | 50.8% | yes |
| 2024 | -35.2% | -38.8% | -63.3% | 45.6% | 61.3% | 65.3% | yes |
| 2025 | -48.8% | -46.8% | -75.4% | 33.8% | 60.2% | 69.5% | no |
| 2026 (partial) | -34.9% | -45.6% | -54.9% | 29.4% | 48.5% | 53.1% | yes |

## Test 2: P1's whole-period Sharpe at least B3's

Result: **pass**. P1 Sharpe 0.34, B3 Sharpe 0.29 (daily returns, n = 3257 days).

## Test 3: C1 (bottom 25) has worse drawdowns than P1

Result: **pass**. C1 was worse in 6 of 9 years (2018, 2021, 2022, 2023, 2025, 2026). Not worse: 2019, 2020, 2024. Whole period: C1 max drawdown -94.4%, P1 -91.3% (worse).

## Whole period, with cost (2018 to 2026)

| Portfolio | CAGR | Vol | Sharpe | Max DD | Worst week | Turnover / yr |
|---|---|---|---|---|---|---|
| B1 | 17.9% | 62.8% | 0.58 | -81.5% | -45.2% | 0.1 |
| B2 | 11.9% | 67.1% | 0.51 | -86.1% | -47.5% | 1.7 |
| B3 | -8.7% | 78.7% | 0.29 | -93.2% | -51.5% | 6.6 |
| B4 | 7.1% | 66.2% | 0.44 | -88.1% | -46.7% | 0.9 |
| P1 | 1.1% | 63.1% | 0.34 | -91.3% | -46.2% | 18.6 |
| P2 | 1.4% | 63.1% | 0.34 | -91.1% | -46.2% | 18.3 |
| P3 | 7.3% | 60.8% | 0.42 | -85.7% | -46.2% | 34.0 |
| P4 | -1.3% | 69.4% | 0.34 | -93.3% | -48.0% | 1.3 |
| C1 | 817.6% | 151.8% | 2.03 | -94.4% | -46.7% | 35.2 |
| C2 median | -3.8% | 80.6% | 0.33 | -95.9% | -50.3% | 98.3 |

C2 median is the median of 200 random-25 runs, metric by metric. Turnover / yr is the summed weekly turnover divided by the years tested.

P1 vs B3: CAGR 1.1% vs -8.7%, vol 63.1% vs 78.7%, Sharpe 0.34 vs 0.29, max drawdown -91.3% vs -93.2%.

## P1 among the 200 random portfolios (C2)

Whole period, with cost. Share of the 200 C2 runs that P1 beats (n = 200):
- Sharpe: P1 beats 53.5%.
- Max drawdown (smaller loss): P1 beats 99.5%.
- Volatility (lower): P1 beats 100.0%.
- CAGR: P1 beats 66.5%.

## GA (P3): in-sample vs out-of-sample

- In-sample Sharpe, mean over 464 weekly fits: 2.12 (fallbacks to equal weight: 0 of 464).
- Out-of-sample Sharpe, whole period: 0.42 with cost, 0.54 without.
- Gap: 1.70. P1 (equal weight) Sharpe is 0.34.
- P3 also beats P1 out of sample.

## Leaks (share of weight-days)

Weight-days = the schedule weight times the days it was held, over all weeks.

- P1: known leaks (stock / pre-IPO tokens, Comtech Gold) 1.1% (comtech-gold 1.1%).
- P1: suspect calm coins 0.3% (kiichain 0.1%, adi-token 0.1%, coindepo 0.2%, wfi 0.0%).
- P3: known leaks (stock / pre-IPO tokens, Comtech Gold) 3.5% (comtech-gold 3.5%).
- P3: suspect calm coins 0.5% (kiichain 0.0%, adi-token 0.0%, coindepo 0.5%, wfi 0.0%).

## Cost: with vs without

| Portfolio | CAGR with cost | CAGR no cost | Sharpe with | Sharpe without |
|---|---|---|---|---|
| B1 | 17.9% | 18.0% | 0.58 | 0.58 |
| B2 | 11.9% | 12.3% | 0.51 | 0.51 |
| B3 | -8.7% | -7.5% | 0.29 | 0.30 |
| B4 | 7.1% | 7.3% | 0.44 | 0.44 |
| P1 | 1.1% | 4.9% | 0.34 | 0.40 |
| P2 | 1.4% | 5.2% | 0.34 | 0.40 |
| P3 | 7.3% | 14.8% | 0.42 | 0.54 |
| P4 | -1.3% | -1.0% | 0.34 | 0.34 |
| C1 | 817.6% | 884.6% | 2.03 | 2.08 |
| C2 median | -3.8% | 17.2% | 0.33 | 0.52 |

## Price data warning

Some held coins jump more than +900% in one day. Most look like bad prices, then fall back. Each jump is a fake gain and, when it reverses, a fake drawdown.

- P1: 0 held coin-days, 0 coins.
- P3: 0 held coin-days, 0 coins.
- C1: 3 held coin-days, 3 coins. Largest: poolz-finance 9,471% on 2023-04-01, gifto 2,230% on 2025-04-27, crpt 1,225% on 2024-09-13.
- B3: 0 held coin-days, 0 coins.

This run uses clean prices: 88 one-day spikes (> 10x, back below 2x within 7 days) and 122 one-day dips (< 1/10, back above half within 7 days) on 65 coins were replaced with the last good close before simulating (a 0% day; the coin stays buyable, so the 7-day look ahead changes no pick or weight). Jumps left above are moves that held for more than 7 days. The filter applies to the simulation only; the Prism grades are unchanged. Per-coin counts are in bad_prices.json.

## Notes

- 2026 is partial: it runs to 1 Dec 2026.
- Weeks where the graded set had fewer than 25 coins: 0.
- Return alone never decides the verdict.

- Rebalance days with no grades at all: 2 of 466 (2025-05-05, 2026-08-17). The count of weeks under 25 coins above covers graded weeks only.
  - 2025-05-05: B3, B4, C1, P1, P2, P3 skipped the rebalance and kept the weights set on 2025-04-28 for 14 days. Not checked: B1, B2, P4 (no weekly grade rebalance). Details in run_info.json.
  - 2026-08-17: B3, B4, C1, P1, P2, P3 skipped the rebalance and kept the weights set on 2026-08-10 for 14 days. Not checked: B1, B2, P4 (no weekly grade rebalance). Details in run_info.json.
