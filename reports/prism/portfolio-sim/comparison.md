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

P1 never held a coin with a bad price spike, so the filter left P1 and B3 exactly as they were. In run 2, P1 lost Comtech Gold (a calm holding), so its CAGR fell by 0.4 points and its volatility rose by 0.3 points. Bitcoin alone (B1) still beats every Prism portfolio on Sharpe (0.58) and drawdown (-81.5%).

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

A close is set to a gap when it is more than 10× the previous good close and a close below 2× falls within the next 7 days (a spike). It is also set to a gap when it is below 1/10 of the previous good close and a close above half returns within 7 days (a dip). A 10× move that holds is kept. The filter applies to the portfolio simulation only. **The Prism grades are unchanged.**

- Totals: **88 spikes and 122 dips on 65 coins** (the same in runs 1b and 2, because the close table is the same).
- Most affected (spikes/dips): hotkeyswap 11/15, neutrino-usd 6/9, ait-protocol 8/5, triumphx 6/5, dforce 4/5, vulcan-forged-lava 5/4, mileverse 2/5, dione-protocol 0/6, reserve 2/4, free-coin 5/0. The full list is in `bad_prices.json` in each clean run.
- Mileverse, the coin behind run 1's +1,628,628% day, had near-zero closes on several days in October 2023. The filter caught them as dips, and they are now gaps.
- C1 held 19 coin-days with a gain above +900% in run 1, and 3 in runs 1b and 2: poolz-finance +9,471% (1 Apr 2023), gifto +2,230% (27 Apr 2025) and crpt +1,225% (13 Sep 2024). These did not fall back within 7 days, so the rule keeps them. C1's CAGR (815%) and Sharpe (2.03) in the clean runs still come from such jumps and mean nothing. Its drawdowns are the part of C1 that matters for the bar.

## Which change moved the verdict

**Neither change moved it.**

- **The price filter** changed only C1. C1's whole-period drawdown went from -99.8% to -94.4%, and its 2023 drawdown went from -99.8% to -25.8%. Test 3 still passes: C1 is worse than P1 in the same 6 years and over the whole period, by 3.1 points.
- **The leak fix** changed only P1 and the portfolios built from it, and only slightly. Every test passes in the same years.

**Run 1b replaces the rough "partly" check in Task 6's report.** That check removed 89 spike coins from P1 as well as from C1, so it changed two things at once. Run 1b cleans the prices for every portfolio, which is the correct test of the spike effect, and it still says "yes".

## How close the passes are

The verdict is "yes", but the margins are thin:
- Test 1 passes with exactly 6 of 9 years. In run 2, 2024 passes on max drawdown by 1.6 points (P1 -37.2% vs B3 -38.8%). One year flipping would make the verdict "partly".
- Test 3 passes with exactly 6 of 9 years. In 2022, C1 is worse than P1 by only 1.5 points (-67.7% vs -66.2%), and the whole-period gap is 3.1 points.
- Test 2: P1 beats B3 on Sharpe (0.34 vs 0.29), but B3 is a weak benchmark (CAGR -8.7%). P1 trails B1, B2 and B4 on Sharpe.

## Weeks with no grades

Two of the 466 rebalance days have no grades at all: 5 May 2025 and 17 Aug 2026. On those days B3, B4, C1, P1, P2 and P3 skip the rebalance and keep the previous week's weights for 14 days. B1, B2 and P4 do not depend on weekly grades. Run 1 reported "weeks under 25 coins: 0" and 466 rebalance days, which hid this. Runs 1b and 2 report it in `verdict.md`, and in `run_info.json` (`rebalance_days_with_grades`: 464, `no_grade_weeks`).
