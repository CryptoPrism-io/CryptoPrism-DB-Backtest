# Trading signals research: verdict

**Do the signals pass the bar on 2018–2025: no**

The book that was tested is the walk-forward **long-only** book. Data is sealed at 2025-11-30. Nothing after that date was read.

## The bar (verbatim)

For the walk-forward selected book:
1. Sharpe above the C2-style random median in ≥ 6 of 8 years;
2. whole-period Sharpe > BTC buy-and-hold;
3. whole-period max drawdown smaller than BTC's.

Shorts ship only if the long+short selected book beats the long-only selected book on whole-period Sharpe.

## Test 1: beat the random median, year by year

Passed in 4 of 8 years. It needs 6. **Fail.**

Each random book uses the same yearly pick and opens a random eligible coin each time the real book opens a trade (200 seeds).

| Year | Pick | Book Sharpe | Random median | Pass | Random slots short (avg of 200) |
|---|---|---|---|---|---|
| 2018 | B-B-k3-fnone-L | -0.31 | -0.07 | no | 2 of 9 |
| 2019 | B-B-k3-fnone-L | 0.57 | -0.31 | yes | 1 of 52 |
| 2020 | B-B-k3-fnone-L | 2.24 | 1.60 | yes | 2 of 92 |
| 2021 | B-B-k3-fnone-L | 1.58 | 0.97 | yes | 4 of 118 |
| 2022 | A-B-k3-f50-L | n/a | n/a | no | 0 of 0 |
| 2023 | A-B-k3-f50-L | 2.30 | 1.42 | yes | 0 of 56 |
| 2024 | A-B-k3-f50-L | 0.72 | 1.00 | no | 0 of 89 |
| 2025 | A-B-k3-f50-L | -1.03 | -0.63 | no | 0 of 60 |

In 2022 the book had no daily returns to measure: it held cash all year (a bear regime for a long-only book). A Sharpe of n/a is not above the random median, so the year counts as a fail.

Whole period: book Sharpe 0.99, random median 0.73.

Slot shortfall: a random trade can end at a different time than the real one. So on some days the random book has no free slot and opens fewer trades than the real book did. The column above shows how many trades were missed, on average.

Check run without the random slot cap (random books open every wanted trade). It does not change the bar; it shows how much the cap moves the random median.

| Year | Book Sharpe | Random median, capped | Random median, uncapped | Beats uncapped |
|---|---|---|---|---|
| 2018 | -0.31 | -0.07 | -0.26 | no |
| 2019 | 0.57 | -0.31 | -0.40 | yes |
| 2020 | 2.24 | 1.60 | 1.66 | yes |
| 2021 | 1.58 | 0.97 | 0.93 | yes |
| 2022 | n/a | n/a | n/a | no |
| 2023 | 2.30 | 1.42 | 1.35 | yes |
| 2024 | 0.72 | 1.00 | 1.00 | no |
| 2025 | -1.03 | -0.63 | -0.69 | no |

Without the cap the book beats the random median in 4 of 8 years. Whole-period uncapped random median Sharpe 0.69.

## Test 2: whole-period Sharpe above bitcoin

Book 0.99, bitcoin 0.69. **Pass.**

## Test 3: whole-period max drawdown smaller than bitcoin's

Book -31.1%, bitcoin -81.5%. **Pass.**

Bitcoin buy-and-hold uses the cleaned close from 2018-01-01 to 2025-11-30, with no costs.

## Book summary, 2018–2025

| book | sharpe | cagr | vol | max_dd | end_value |
|---|---|---|---|---|---|
| selected (long-only) | 0.99 | 19.2% | 19.7% | -31.1% | 403 |
| long-only selected | 0.99 | 19.2% | 19.7% | -31.1% | 403 |
| long+short selected | 0.94 | 18.3% | 20.1% | -35.7% | 379 |
| bitcoin buy-and-hold | 0.69 | 26.4% | 64.8% | -81.5% | 639 |

## Yearly picks

Each year's pick is the config with the best with-cost Sharpe on all days from 2014-01-01 to the end of the year before, at 10% short funding. The Sharpe is pooled over those days, not a mean of yearly Sharpes. Ties go to the config name.

| Year | Long+short pick | Train Sharpe | Long-only pick | Train Sharpe |
|---|---|---|---|---|
| 2018 | B-B-k3-fnone-L | 2.55 | B-B-k3-fnone-L | 2.55 |
| 2019 | B-B-k3-fnone-LS | 2.25 | B-B-k3-fnone-L | 2.19 |
| 2020 | B-B-k3-fnone-LS | 2.01 | B-B-k3-fnone-L | 1.97 |
| 2021 | B-B-k3-fnone-LS | 2.00 | B-B-k3-fnone-L | 1.99 |
| 2022 | A-B-k3-f50-LS | 1.93 | A-B-k3-f50-L | 1.92 |
| 2023 | A-B-k3-f50-LS | 1.83 | A-B-k3-f50-L | 1.81 |
| 2024 | A-B-k3-f50-LS | 1.87 | A-B-k3-f50-L | 1.86 |
| 2025 | A-B-k3-f50-L | 1.75 | A-B-k3-f50-L | 1.75 |

Config names read regime-entry-k-floor-book. For example `C-B-k2-fnone-L` is regime C, breakout entries, trail at 2 ATR, no grade floor, long only.

## Long-only vs long+short

Long-only book Sharpe 0.99. Long+short book Sharpe 0.94. Long+short is not higher, so **shorts do not ship**.

## Funding sensitivity

Shorts pay a daily funding cost. Long-only books do not change with it.

Each row re-ranks the yearly picks at that funding level, so the picks can differ between rows.

| funding | long+short walk-forward Sharpe | long+short walk-forward max DD | frozen config Sharpe 2014–2025 |
|---|---|---|---|
| 0% | 0.94 | -35.6% | 1.54 |
| 10% | 0.94 | -35.7% | 1.54 |
| 30% | 0.97 | -31.1% | 1.54 |

## Top 10 and bottom 10 configs

Ranked by with-cost Sharpe on 2014-01-01..2025-11-30 at 10% funding. All 180 configs at all three funding levels are in grid.csv.

### Top 10

| config | sharpe | cagr | max_dd | trades |
|---|---|---|---|---|
| A-B-k3-f50-L | 1.54 | 34.4% | -31.1% | 586 |
| A-B-k3-f50-LS | 1.52 | 34.6% | -35.7% | 665 |
| B-B-k3-fnone-L | 1.44 | 29.5% | -33.3% | 681 |
| A-B-k3-fnone-L | 1.44 | 31.0% | -31.8% | 713 |
| B-B-k3-fnone-LS | 1.42 | 29.6% | -37.8% | 760 |
| A-B-k3-fnone-LS | 1.42 | 31.2% | -36.3% | 792 |
| B-B-k3-f50-L | 1.37 | 26.7% | -30.0% | 562 |
| B-B-k3-f50-LS | 1.35 | 26.9% | -34.6% | 641 |
| C-B-k3-fnone-L | 1.35 | 28.1% | -33.5% | 776 |
| C-B-k3-fnone-LS | 1.31 | 27.9% | -33.3% | 904 |

### Bottom 10

| config | sharpe | cagr | max_dd | trades |
|---|---|---|---|---|
| B-R-k3-fnone-LS | -0.14 | -3.6% | -73.8% | 4325 |
| B-R-k1.5-fnone-L | -0.17 | -6.6% | -83.8% | 3281 |
| A-R-k2-f50-LS | -0.18 | -7.1% | -85.0% | 4211 |
| A-R-k2-fnone-LS | -0.19 | -7.4% | -88.7% | 5009 |
| B-R-k2-fnone-LS | -0.27 | -8.3% | -87.0% | 4498 |
| A-R-k1.5-f50-LS | -0.27 | -12.3% | -94.5% | 4441 |
| B-R-k2-f50-LS | -0.28 | -8.0% | -81.9% | 3748 |
| B-R-k1.5-f50-LS | -0.36 | -12.8% | -93.2% | 3987 |
| A-R-k1.5-fnone-LS | -0.36 | -15.2% | -96.5% | 5329 |
| B-R-k1.5-fnone-LS | -0.45 | -15.6% | -95.5% | 4750 |

## Trades by entry rule and side

`frozen` is the frozen config over 2014-01-01..2025-11-30. `picks` is the trades each yearly pick opened in its own year (2018–2025). For an ALL config, a trade is counted under the single rule with the highest daily rank on the signal day. Win = net P&L above zero. R = gross P&L over the initial risk.

| source | rule | side | trades | win_rate | avg_r | avg_hold_days | trades_per_year |
|---|---|---|---|---|---|---|---|
| frozen | B | long | 586 | 43.2% | 0.77 | 17.6 | 49.1 |
| picks | B | long | 476 | 37.8% | 0.37 | 16.8 | 60.1 |

Every pick and the frozen config use rule B, so only B shows above. The best config for each entry rule, over 2014-01-01..2025-11-30 at 10% funding:

| entry | config | sharpe | cagr | max_dd | trades_per_year |
|---|---|---|---|---|---|
| B | A-B-k3-f50-L | 1.54 | 34.4% | -31.1% | 49 |
| ALL | C-ALL-k3-f50-L | 1.16 | 23.0% | -29.9% | 117 |
| P | C-P-k3-f50-L | 0.95 | 14.7% | -31.7% | 64 |
| S | C-S-k3-f50-LS | 0.84 | 16.1% | -24.2% | 159 |
| R | C-R-k3-f50-L | 0.67 | 7.8% | -23.4% | 83 |

Trades of those same best configs, 2014-01-01..2025-11-30, long and short apart. Win = net P&L above zero. R = gross P&L over the initial risk. An ALL config's trades are counted under ALL.

| entry | config | side | trades | win_rate | avg_r | avg_hold_days | trades_per_year |
|---|---|---|---|---|---|---|---|
| B | A-B-k3-f50-L | long | 586 | 43.2% | 0.77 | 17.6 | 49.1 |
| ALL | C-ALL-k3-f50-L | long | 1391 | 35.9% | 0.23 | 9.7 | 116.7 |
| P | C-P-k3-f50-L | long | 769 | 32.6% | 0.29 | 12.5 | 64.5 |
| S | C-S-k3-f50-LS | long | 843 | 34.8% | 0.20 | 10.2 | 70.7 |
| S | C-S-k3-f50-LS | short | 1049 | 38.9% | 0.09 | 15.5 | 88.0 |
| R | C-R-k3-f50-L | long | 986 | 35.3% | 0.12 | 7.3 | 82.7 |

## Coins in the universe per year

Before late 2017 there are fewer than 100 graded coins. So the early training years are thin.

| year | mean | min | max | days_with_none |
|---|---|---|---|---|
| 2014 | 10.2 | 0 | 13 | 9 |
| 2015 | 11.0 | 8 | 13 | 0 |
| 2016 | 20.3 | 11 | 27 | 0 |
| 2017 | 61.1 | 23 | 100 | 0 |
| 2018 | 100.0 | 100 | 100 | 0 |
| 2019 | 100.0 | 100 | 100 | 0 |
| 2020 | 100.0 | 100 | 100 | 0 |
| 2021 | 100.0 | 100 | 100 | 0 |
| 2022 | 100.0 | 100 | 100 | 0 |
| 2023 | 100.0 | 100 | 100 | 0 |
| 2024 | 100.0 | 100 | 100 | 0 |
| 2025 | 98.3 | 0 | 100 | 5 |

## Frozen rules

`A-B-k3-f50-L`: regime A, entry B, trail k = 3 ATR, grade floor 50, book long only.

It is the best with-cost Sharpe on 2014-01-01..2025-11-30 at 10% funding among long-only configs (shorts do not ship). Sharpe 1.54, CAGR 34.4%, max drawdown -31.1%. These rules go to the forward sample unchanged.

## What was not tested

- Any rule, parameter or filter outside the 180 configs.
- Other cost levels. Fees and slippage are fixed at 0.2% per side.
- Other slot counts, risk per trade, notional caps or gross caps.
- Coins outside the daily top 100, and intraday data.
- The forward sample (1 Dec 2025 onward). It stays sealed until Task 7.
- Random controls for the frozen config. The bar uses the walk-forward book only.

## Known simplifications

- **Year switch.** The selected book takes year Y's daily returns from the pick's own full run. So trades open on 31 December carry into the next year inside the old pick's run, and the new pick starts with whatever its own run held. A real switch would close or keep positions at the year boundary.
- **Random slot shortfall.** Random books keep the slot cap, so they open a few fewer trades than the real book (see Test 1).
- Random books use 10% funding, the same as the selected book.
- Trades still open on 2025-11-30 are marked at that close with no exit cost.

Runtime: 278 s for the grid, picks, 200-seed controls and files.
