# Prism portfolio backtest: three runs compared

**Short answer: the verdict is "yes" in all three runs. Neither the leak fix nor the bad-price filter moved it.** Run 2 (fixed rules, clean prices) is the run to rely on.

The three runs:
- **Run 1** (`run1-today-rules/`): today's universe rules, raw prices. Committed in Task 6 and not changed here.
- **Run 1b** (`run1b-today-rules-clean/`): the same grades as run 1, with clean prices. This isolates the price effect.
- **Run 2** (`run2-fixed-rules/`): grades rebuilt on the fixed rules, with clean prices.

All runs cover 1 Jan 2018 to 1 Dec 2026, rebalance every 7 days, and charge 0.2% of turnover. Bar tests use the with-cost results.

## Verdict and bar tests

| | Run 1 | Run 1b | Run 2 |
|---|---|---|---|
| Rules / prices | today / raw | today / clean | fixed / clean |
| **Verdict** | **yes** (3 of 3) | **yes** (3 of 3) | **yes** (3 of 3) |
| Test 1: P1 safer than B3 and C2 median (need 6 of 9) | pass, 6 of 9 | pass, 6 of 9 | pass, 6 of 9 |
| Years passed | 2018, 2021–2024, 2026 | same | same |
| Test 2: P1 Sharpe ≥ B3 | pass, 0.34 vs 0.29 | pass, 0.34 vs 0.29 | pass, 0.34 vs 0.29 |
| Test 3: C1 drawdown worse than P1 (need 6 of 9 and whole period) | pass, 6 of 9 | pass, 6 of 9 | pass, 6 of 9 |
| Years passed | 2018, 2021–2023, 2025, 2026 | same | same |
| C1 vs P1 whole-period max drawdown | -99.8% vs -91.3% | -94.4% vs -91.3% | -94.4% vs -91.3% |

## P1 against B3, whole period, with cost

| | CAGR | Vol | Sharpe | Max drawdown |
|---|---|---|---|---|
| Run 1: P1 | 1.1% | 63.1% | 0.34 | -91.3% |
| Run 1b: P1 | 1.1% | 63.1% | 0.34 | -91.3% |
| Run 2: P1 | 0.7% | 63.4% | 0.34 (0.336) | -91.3% |
| B3 (all runs) | -8.7% | 78.7% | 0.29 | -93.2% |

P1, B3 and the other P and B portfolios never held a bad close, so the filter left them exactly as they were. In run 2, P1 lost Comtech Gold (a calm holding), so its CAGR fell by 0.4 points and its volatility rose by 0.3 points. Bitcoin alone (B1) still beats every Prism portfolio on Sharpe (0.58) and drawdown (-81.5%).

## Leak shares (P1 and P3, share of weight-days)

Weight-days = schedule weight × days held, summed over all weeks.

| | Run 1 | Run 1b | Run 2 |
|---|---|---|---|
| P1: known leaks (stock / pre-IPO tokens, gold tokens) | 1.1% (all Comtech Gold) | 1.1% | 0.0% |
| P3: known leaks | 3.5% (all Comtech Gold) | 3.5% | 0.0% |
| P1: suspect calm coins (KiiChain, ADI, CoinDepo, WFI) | 0.3% | 0.3% | 0.3% |
| P3: suspect calm coins | 0.5% | 0.5% | 0.5% |

The suspect calm coins stay graded. The evidence is in `suspect-coins.md`.

## Coins newly excluded by the fixed rules

The rule change removed 1,755 graded coin-days, from 4 coins. No coin was added. The other grades moved a little because the ranks are cross-sectional: the mean change was 0.04 points on the 0–100 scale (99th percentile 0.23). P1's picks differed in 133 of 464 weeks, almost all of them Comtech Gold swapped for the next coin.

| Coin | Why | Graded days removed | Run 1 P1 weight-days | Run 1 P1 share |
|---|---|---|---|---|
| comtech-gold | gold token at one gram of gold, now a commodity by id | 1,442 | 36.4 | 1.12% |
| openai-pre-ipo-stock-republic | pre-IPO stock token, now tokenized_asset | 113 | 0 | 0% |
| spacex-pre-ipo-stock-republic | pre-IPO stock token, now tokenized_asset | 113 | 0 | 0% |
| vnx-gold | gold token at one gram of gold, now a commodity by id | 87 | 0 | 0% |

Run 1's P2 held Comtech Gold for 36.3 weight-days, and run 1's P3 held it for 3.5% of weight-days. C1 and B3 never held any of the four. Gold-KAU and GOLDGR also became commodities by id, but neither was ever graded.

The new "stock" / "pre-ipo" rule was checked against every slug in the local OHLCV data. Besides the two pre-IPO tokens, it matches only slugs that were already excluded as tokenised stocks, plus `4stock` and `gstock`. Those two are meme tokens (priced near $0.01, 250–390% yearly volatility, $7–16M daily volume), so they are on the allow-list and stay crypto.

## Bad-price filter

A close is a spike when it is more than 10× the previous good close and a close below 2× follows within the next 7 days. It is a dip when it is below 1/10 of the previous good close and a close above half follows within 7 days. A bad close is **replaced with the last good close**, so the coin shows a 0% return that day and stays buyable. A 10× move that holds is kept. The filter applies to the portfolio simulation only. **The Prism grades are unchanged.**

**No look-ahead in decisions.** The filter decides from days t+1 to t+7 whether a close is bad. The first version set bad closes to gaps (NaN). On a rebalance day the engine drops a coin with no price, so next week's prices could change a pick: C1 had 7 such cases (4% weight each), and C2 may have had some. Fix round 1 fills bad closes with the last good close instead, so no pick or weight depends on the filter. The filter only changes the returns a portfolio earns. A test puts a spike on a rebalance day and checks that the coin stays in the portfolio at its last good price.

**An assumption to keep in mind.** The rule also removes a real pump that falls back within 7 days. It treats every portfolio the same, but only portfolios that buy such coins (C1, and some C2 runs) are affected, and it makes C1's drawdowns look milder. That works against test 3, so it does not flatter the Prism Score.

- Totals: **88 spikes and 122 dips on 65 coins** (the same in runs 1b and 2, because the close table is the same).
- Most affected (spikes/dips): hotkeyswap 11/15, neutrino-usd 6/9, ait-protocol 8/5, triumphx 6/5, dforce 4/5, vulcan-forged-lava 5/4, mileverse 2/5, dione-protocol 0/6, reserve 2/4, free-coin 5/0. The full list is in `bad_prices.json` in each clean run.
- Mileverse, the coin behind run 1's +1,628,628% day, had near-zero closes on several days in October 2023. The filter caught them as dips, and they now carry the last good close.
- C1 held 19 coin-days with a gain above +900% in run 1, and 3 in runs 1b and 2: poolz-finance +9,471% (1 Apr 2023), gifto +2,230% (27 Apr 2025) and crpt +1,225% (13 Sep 2024). These did not fall back within 7 days, so the rule keeps them. C1's CAGR (818% in run 1b, 821% in run 2) and Sharpe (2.03) in the clean runs still come from such jumps and mean nothing. Its drawdowns are the part of C1 that matters for the bar.

## Which change moved the verdict

**Neither change moved it.**

- **The price filter (run 1 to run 1b)** moved C1 and the C2 runs. P1–P4 and B1–B4 did not change.
  - C1: whole-period drawdown -99.8% → -94.4%; 2023 drawdown -99.8% → -25.8%; 2025 drawdown -88.6% → -63.1%; CAGR 4,695% → 818%.
  - C2 median (a test 1 comparator): drawdown in 2021 -65.4% → -64.9%, 2023 -50.0% → -49.8%, 2025 -76.6% → -75.4%, 2026 -54.7% → -54.9%; whole-period Sharpe 0.36 → 0.33.
  - Test 3 still passes in the same 6 years and over the whole period, by 3.1 points.
- **The leak fix (run 1b to run 2)** moved every grade-based portfolio, because removing 4 coins shifts everyone's cross-sectional rank. B3 and B4 did not change, since their top 10 by market cap never included the removed coins.
  - P1: CAGR 1.1% → 0.7%, Sharpe 0.340 → 0.336; drawdown in 2022 -65.9% → -66.2%, 2024 -35.2% → -37.2%, 2025 -48.8% → -49.8%.
  - P2: CAGR 1.4% → 1.0%, Sharpe 0.345 → 0.341. P3: CAGR 7.3% → 6.2%, Sharpe 0.42 → 0.41. P4: 2025 drawdown -37.0% → -41.1%.
  - C1: CAGR 818% → 821%; 2023 drawdown -25.8% → -25.1%.
  - C2 median: drawdown in 2022 -81.4% → -81.0%, 2025 -75.4% → -76.0%; CAGR -3.8% → -6.5%.
  - Every test passes in the same years.
- **Fix round 1 (gaps → last good close)** changed only C1 and C2, and only slightly. C1's CAGR moved by 3 points (815% → 818% in run 1b), its drawdowns did not change, and the C2 median's 2026 drawdown moved by 0.05 points in run 1b. No bar result changed.

**Run 1b replaces the rough "partly" check in Task 6's report.** That check removed 89 spike coins from P1 as well as from C1, so it changed two things at once. Run 1b cleans the prices for every portfolio, which is the correct test of the spike effect, and it still says "yes".

## How close the passes are

The verdict is "yes", but the margins are thin:
- Test 1 passes with exactly 6 of 9 years. In run 2, 2024 passes on max drawdown by 1.6 points (P1 -37.2% vs B3 -38.8%; 3.6 points in run 1b). One year flipping would make the verdict "partly".
  - 2018 is almost as thin: P1 -91.2% vs B3 -93.2%, a pass by only 1.9 points (run 1b's closest pass).
  - The 6 passing years include the partial 2026 (to 1 Dec, 335 days), so the "yes" leans on an 11-month year. The spec allows this.
- Test 3 passes with exactly 6 of 9 years. In run 2's 2022, C1 is worse than P1 by only 1.5 points (-67.7% vs -66.2%; 1.8 points in run 1b), and the whole-period gap is 3.1 points (-94.4% vs -91.3%) in both clean runs.
- Test 2: P1 beats B3 on Sharpe (0.34 vs 0.29), but B3 is a weak benchmark (CAGR -8.7%). P1 trails B1, B2 and B4 on Sharpe.

## Weeks with no grades

Two of the 466 rebalance days have no grades at all: 5 May 2025 and 17 Aug 2026. On those days B3, B4, C1, P1, P2 and P3 skip the rebalance and keep the previous week's weights for 14 days (computed from the schedule in `run_info.json`, `held_days`). B1, B2 and P4 do not rebalance on weekly grades, so they are not checked. Run 1 reported "weeks under 25 coins: 0" and 466 rebalance days, which hid this. Runs 1b and 2 report it in `verdict.md`, and in `run_info.json` (`rebalance_days_with_grades`: 464, `no_grade_weeks`).
