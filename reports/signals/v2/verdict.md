# Signals v2: coin choice on breakout days

**Does any candidate pass the bar: no.**

Data sealed at 2025-11-30. Nothing after that date was read; the forward sample stays sealed.

## What was tested

The live rules A-B-k3-f50-L stay as they are: BTC above its 200-day average (regime A), the breakout entry (a close above the 55-day high on 1.5x volume while the coin is calm), the 3-ATR trail, grade floor 50, long only, 1% risk per trade, 10 slots. The same coins fire on the same days. Only the order in which the fired coins fill the free slots changes. The candidates, all of them, fixed before any result:

- (1) relative strength vs BTC, 126 days
- (2) breakout strength: ATRs above the 55-day high
- (3) Prism grade, safest first
- (4) volume surge: 5-day vs 50-day median volume (USD)
- (5) combined: mean within-day rank of 1, 2 and 4

The live rule ranks by its own breakout volume ratio (5-day vs 50-day mean of close × volume). It is the reference row.

## The bar (verbatim, from v1)

For the walk-forward selected book:
1. Sharpe above the C2-style random median in ≥ 6 of 8 years;
2. whole-period Sharpe > BTC buy-and-hold;
3. whole-period max drawdown smaller than BTC's.

Shorts ship only if the long+short selected book beats the long-only selected book on whole-period Sharpe.

Each candidate is a fixed rule, so its walk-forward book uses the same rule every year. The last row is the honest walk-forward version: each year it takes the candidate with the best Sharpe over 2014..Y−1. Random books: 200 seeds, the same days and counts as the candidate's own trades, a random coin that passes the same gates (universe, price-jump guard, grade floor 50), the same slots, sizing and exits.

## Results, 2018–2025

Bitcoin: Sharpe 0.69, max drawdown -81.5%.

| candidate | test 1 years | Sharpe | random median Sharpe | max DD | vs BTC | bar |
|---|---|---|---|---|---|---|
| live rule (v1 ranking: 5d/50d mean of close × volume) | 3/8 FAIL | 1.24 | 0.86 | -31.1% | Sharpe pass, DD pass | no |
| (1) relative strength vs BTC, 126 days | 3/8 FAIL | 1.13 | 0.87 | -30.9% | Sharpe pass, DD pass | no |
| (2) breakout strength: ATRs above the 55-day high | 3/8 FAIL | 1.00 | 0.86 | -31.6% | Sharpe pass, DD pass | no |
| (3) Prism grade, safest first | 3/8 FAIL | 1.08 | 0.83 | -30.9% | Sharpe pass, DD pass | no |
| (4) volume surge: 5-day vs 50-day median volume (USD) | 3/8 FAIL | 1.25 | 0.86 | -31.4% | Sharpe pass, DD pass | no |
| (5) combined: mean within-day rank of 1, 2 and 4 | 3/8 FAIL | 1.19 | 0.86 | -31.2% | Sharpe pass, DD pass | no |
| walk-forward choice among (1)-(5) | 3/8 FAIL | 1.24 | 0.85 | -31.4% | Sharpe pass, DD pass | no |

### Test 1 year by year (book Sharpe / random median)

| candidate | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---|---|---|---|---|---|---|---|
| live rule | 0.14 / 0.38 | -0.96 / -0.37 | 2.76 / 1.84 ✓ | 2.71 / 1.45 ✓ | n/a / n/a | 2.30 / 1.42 ✓ | 0.72 / 1.00 | -1.03 / -0.63 |
| (1) relative strength vs BTC, 126 days | -0.10 / 0.23 | -0.91 / -0.29 | 2.85 / 1.90 ✓ | 2.43 / 1.26 ✓ | n/a / n/a | 2.00 / 1.48 ✓ | 0.51 / 0.98 | -1.06 / -0.59 |
| (2) breakout strength | 0.13 / 0.39 | -0.88 / -0.29 | 3.04 / 1.91 ✓ | 1.56 / 1.35 ✓ | n/a / n/a | 2.16 / 1.44 ✓ | 0.67 / 0.92 | -1.13 / -0.63 |
| (3) Prism grade, safest first | 0.06 / 0.34 | -1.00 / -0.40 | 2.98 / 1.94 ✓ | 2.12 / 1.34 ✓ | n/a / n/a | 1.86 / 1.44 ✓ | 0.67 / 0.90 | -1.00 / -0.61 |
| (4) volume surge | 0.14 / 0.36 | -1.04 / -0.31 | 3.05 / 1.82 ✓ | 2.64 / 1.38 ✓ | n/a / n/a | 2.31 / 1.47 ✓ | 0.59 / 0.98 | -1.04 / -0.66 |
| (5) combined | 0.14 / 0.38 | -0.82 / -0.37 | 3.01 / 1.90 ✓ | 2.38 / 1.33 ✓ | n/a / n/a | 2.25 / 1.40 ✓ | 0.48 / 1.05 | -1.13 / -0.66 |
| walk-forward choice among (1)-(5) | 0.06 / 0.34 | -1.00 / -0.40 | 3.05 / 1.82 ✓ | 2.64 / 1.38 ✓ | n/a / n/a | 2.31 / 1.47 ✓ | 0.59 / 0.98 | -1.04 / -0.66 |

2022 is a bear year under regime A: the book holds cash, has no Sharpe, and the year counts as a fail for every candidate. So the best any candidate can do is 7 of 8.

Walk-forward choice picks: 2018 grade, 2019 grade, 2020 volsurge, 2021 volsurge, 2022 volsurge, 2023 volsurge, 2024 volsurge, 2025 volsurge.

## Why the rankings barely differ

The ranking only matters on days when more coins fire than the book can open. From 2018 to 2025 the live rule opened trades on 287 days. On 46 of them more coins fired than it opened, so the order chose (456 trades from 712 candidates on entry days). On 306 more bull days coins fired but every slot was full. Once a ranking picks a different coin, later free slots and exits differ too, so paths drift apart.

A second control shuffles the order of the fired coins at random (50 seeds). Its median whole-period Sharpe is 1.09. Years in which each candidate beats the shuffle median:

| candidate | years above shuffle median |
|---|---|
| live rule | 6/8 |
| (1) relative strength vs BTC, 126 days | 4/8 |
| (2) breakout strength | 4/8 |
| (3) Prism grade, safest first | 4/8 |
| (4) volume surge | 5/8 |
| (5) combined | 5/8 |

This control is information, not part of the bar: it asks whether the order adds anything over a random order of the same breakouts.

## Robustness of the best candidate: (4) volume surge: 5-day vs 50-day median volume (USD)

Best = most test-1 years, then whole-period Sharpe. It is picked on the same 2018–2025 data it is judged on, so its numbers lean optimistic. Each check changes one setting from v1's checks.py and rebuilds the 200 random books under it. The rule is fixed (no re-pick).

| check | Sharpe | max DD | test 1 | Sharpe > BTC | DD < BTC | bar | live rule, v1 (test 1, Sharpe) |
|---|---|---|---|---|---|---|---|
| as tested | 1.25 | -31.4% | FAIL 3/8 | pass | pass | no | 3/8, 1.24 |
| trail k = 2 | 0.83 | -45.4% | FAIL 3/8 | pass | pass | no | 3/8, 0.99 |
| trail k = 4 | 1.26 | -26.2% | FAIL 5/8 | pass | pass | no | 5/8, 1.10 |
| costs doubled (0.4% per side) | 1.19 | -32.5% | FAIL 3/8 | pass | pass | no | 3/8, 1.18 |
| book size 5 slots | 1.40 | -21.0% | FAIL 4/8 | pass | pass | no | 4/8, 0.99 |
| book size 15 slots | 1.24 | -34.1% | FAIL 3/8 | pass | pass | no | 3/8, 1.24 |
| without the best year | 0.92 | -31.4% | FAIL 2/7 | pass | pass | no | 2/7, 0.96 |
| universe top 50 | 0.55 | -26.5% | FAIL 3/8 | FAIL | pass | no | 3/8, 0.56 |
| universe top 150 | 0.96 | -29.6% | FAIL 3/8 | pass | pass | no | 4/8, 0.97 |

Test 1 passes in 0 of 9 checks; the full bar in 0 of 9.

## Verdict

**Passes the bar: no.**

- Candidates that pass all three tests: 0 of 5.
- Best candidate: (4) volume surge: 5-day vs 50-day median volume (USD), test 1 in 3 of 8 years, Sharpe 1.25 vs random median 0.86. The live rule: 3 of 8, Sharpe 1.24.
- Walk-forward choice among the five: 3 of 8, Sharpe 1.24.
- Every candidate keeps tests 2 and 3 (beats bitcoin on Sharpe and drawdown) because those come from the timing, exits and regime, which did not change.
- **Worth spending the sealed forward sample on: no.** No ranking beats random choice steadily on 2018–2025, so a forward test would most likely confirm that and use up the only clean sample. Keep the seal for a rule that first passes in-sample (for example a different entry filter, not a different order).

## Notes

- Within-day rank for (5): percentile rank among the coins that fired that day, for each of (1), (2) and (4); the mean skips a missing part. A fired coin with no score at all goes to the back of the queue.
- (4) uses the median of `volume` (already USD) over 5 and 50 days. v1's ratio uses close × volume, which also rises with price; the breakout filter itself still uses v1's ratio, because the entry timing is fixed.
- (3) grade is the daily Prism grade, 0..100, higher = healthier.
- Random books keep the slot cap, as in v1. Trades still open on 2025-11-30 are marked at that close.
- The year-switch simplification of v1 applies only to the walk-forward-choice row.
- Runtime: 799 s for the candidates and controls, 1025 s for the robustness checks.
