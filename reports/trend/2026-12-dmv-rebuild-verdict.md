# DMV rebuild research verdict (December 2026)

## Headline

**All three reads fall back to their baseline.** No candidate passed the bar fixed in the spec.
- **Trend** ships plain past return (`base_return`). No candidate beat both baselines in 6 of 9 years at both horizons.
- **Trend quality** ships inverse past volatility (`base_vol`). The new quality read never beat it (0 of 9 years at both horizons).
- **Risk-adjusted return** ships plain past return (`base_return`). No candidate beat today's Valuation pillar in more than 4 of 9 years.

The second finding matters as much as the first. **Over the next 2 to 4 weeks, coins that went up the most tend to do slightly worse than the median coin.** Every return-based read has a negative mean Spearman with forward relative return (about -0.03 to -0.04). Plain return is the most negative of all. So "Trend" and "Risk-adjusted return" are descriptions of what happened, not forecasts. That fits the spec's non-goal ("predicting returns"), but the app and API docs must not suggest that a high Trend rank means the coin will keep outperforming.

Today's DMV pillars "beat" plain return in most years only because they sit closer to zero (they carry less of this reversal), not because they predict anything. Today's Durability is worse than useless for steadiness: its Spearman with forward steadiness is negative in all 9 years.

Data: OHLCV 2013-04-28 to 2026-12-01. Graded set: Prism's graded set (`panel_0.5.parquet`) plus at least 90 days since the coin's first OHLCV row. long_share and the "strong" cuts were chosen on 2014-2017 only. Test years 2018-2026 (9 years). **2026 is partial** (to 1 Dec, and 28-day labels stop at 3 Nov). All numbers come from `trend/run.py` (`.venv-prism/bin/python -m trend.run`):
- `reports/trend/year_table.csv`: every (read, column, horizon, year);
- `reports/trend/verdict.json`: the win rule's output;
- `reports/trend/choices.json`: long_share and strong;
- `reports/trend/checks.json`: coverage, today's DMV vs plain return, direction words.

## How each read was judged

- **Spearman:** per day, the rank correlation between the read and the label, among graded coins (days with under 10 coins skipped). Averaged per year. The headline is the mean of the nine yearly values.
- **Labels:** Trend and Risk-adjusted return use forward relative return (the coin's return over the next 14 or 28 days minus the median graded coin's). Trend quality uses the forward dip and minus the forward volatility (the mean of the two Spearmans), so higher means steadier.
- **Fair comparison:** each read's candidates and baselines are scored only on the coin-days where all of them and the label are known.
- **Win rule:** beat both baselines on Spearman in at least 6 of 9 years at 14 days and at 28 days, and have a lower median daily rank change than plain return.
- **Rank change:** the median absolute day-to-day change in a coin's 0-100 rank, pooled over 2018-2026 (lower is steadier).

## Trend: falls back to plain return

| Column | Mean Spearman 14d | Mean Spearman 28d | Years beating plain return (14d / 28d) | Years beating today's Momentum (14d / 28d) | Rank change | Steadier than return? |
|---|---|---|---|---|---|---|
| trend_c (return only) | -0.040 | -0.043 | 0 / 0 (same column) | 2 / 3 | 4.39 | no (equal) |
| trend_a (return + slope + ADX) | -0.033 | -0.040 | 6 / 5 | 3 / 3 | 2.76 | yes |
| trend_b (classic indicators) | -0.026 | -0.031 | 6 / 6 | 1 / 0 | 3.82 | yes |
| base_return (plain return) | -0.040 | -0.043 | - | 2 / 3 | 4.39 | - |
| base_dmv_momentum (today) | -0.014 | -0.021 | 7 / 6 | - | 8.48 | no |

Common coin-days per year at 14 days: 53,812 (2018) to 372,306 (2024).

Why it falls back:
- No candidate beats today's Momentum in more than 3 of 9 years. Today's Momentum is closer to zero, so it "wins" on Spearman.
- trend_b is the only one that beats plain return at both horizons (6 / 6), but it beats today's Momentum in only 1 and 0 years.
- trend_a is steadier than plain return (2.76 vs 4.39), but beats it in only 5 years at 28 days.
- Every Spearman is negative in 7 or more of 9 years. Higher past return goes with lower next-2-to-4-week relative return.

## Trend quality: falls back to inverse past volatility

| Column | Mean Spearman 14d | Mean Spearman 28d | Years beating past volatility (14d / 28d) | Years beating today's Durability (14d / 28d) | Rank change |
|---|---|---|---|---|---|
| quality (up-day share + shallow dip) | 0.260 | 0.277 | 0 / 0 | 9 / 9 | 3.50 |
| base_vol (inverse past volatility) | 0.481 | 0.483 | - | 9 / 9 | 1.03 |
| base_dmv_durability (today) | -0.062 | -0.042 | 0 / 0 | - | 1.70 |
| base_return (for reference) | -0.019 | 0.004 | - | - | 4.39 |

Why it falls back:
- The new quality read does predict steadiness (positive in all 9 years, 0.19 to 0.38). But inverse past volatility is much stronger (0.36 to 0.56 every year) and steadier day to day (1.03 vs 3.50).
- Past volatility is simply the best guess of future volatility and dips. Up-day share and the past dip add noise on top of it.
- Today's Durability is negative in all 9 years at both horizons: a high Durability is followed by slightly bigger dips and swings.

## Risk-adjusted return: falls back to plain return

| Column | Mean Spearman 14d | Mean Spearman 28d | Years beating plain return (14d / 28d) | Years beating today's Valuation (14d / 28d) | Rank change | Steadier than return? |
|---|---|---|---|---|---|---|
| rar_a (Sortino) | -0.034 | -0.040 | 8 / 5 | 2 / 3 | 4.57 | no |
| rar_c (beta residual) | -0.033 | -0.039 | 7 / 7 | 3 / 3 | 4.15 | yes |
| rar_b (six ratios) | -0.029 | -0.034 | 8 / 7 | 3 / 4 | 4.91 | no |
| base_return (plain return) | -0.040 | -0.043 | - | 3 / 3 | 4.41 | - |
| base_dmv_valuation (today) | -0.021 | -0.032 | 6 / 6 | - | 2.57 | yes |

Common coin-days per year at 14 days: 53,693 (2018) to 366,780 (2024).

Why it falls back:
- rar_c beats plain return in 7 of 9 years at both horizons and is steadier. It would pass against plain return alone. It fails against today's Valuation (3 of 9).
- As with Trend, today's Valuation wins by being closer to zero, not by predicting.

## Today's DMV against plain return

Does the old pillar beat the plain baseline at all? (Spearman, years out of 9.)

| Old pillar | Plain baseline | 14d: years old beats plain | 28d: years old beats plain | Mean old (14d / 28d) | Mean plain (14d / 28d) |
|---|---|---|---|---|---|
| Momentum | plain return | 7 | 6 | -0.014 / -0.021 | -0.040 / -0.043 |
| Valuation | plain return | 6 | 6 | -0.021 / -0.032 | -0.040 / -0.043 |
| Durability | inverse volatility | 0 | 0 | -0.062 / -0.042 | 0.481 / 0.483 |

- Momentum and Valuation "beat" plain return because all of these are negative and the old pillars are smaller. None of them is positive on average. They are less wrong, not right.
- Today's Momentum is also the jumpiest read tested (rank change 8.48, about twice plain return's 4.39).
- Durability loses to inverse volatility in every year by a wide margin.

## The direction words

The words come from each coin's own blended 14-day and 90-day return and moving-average slope (long_share 0.5), not from its rank. Share of each word among graded coins with a word:

| Year | Strong uptrend | Uptrend | Sideways | Downtrend | Strong downtrend | n coin-days |
|---|---|---|---|---|---|---|
| 2014 | .019 | .185 | .179 | .617 | 0 | 3,287 |
| 2015 | .014 | .305 | .195 | .487 | 0 | 3,970 |
| 2016 | .032 | .389 | .225 | .353 | 0 | 6,895 |
| 2017 | .150 | .500 | .176 | .174 | 0 | 19,052 |
| 2018 | .018 | .162 | .192 | .627 | 0 | 54,135 |
| 2019 | .008 | .298 | .176 | .518 | 0 | 79,943 |
| 2020 | .021 | .404 | .218 | .357 | 0 | 118,871 |
| 2021 | .068 | .420 | .203 | .310 | 0 | 217,113 |
| 2022 | .004 | .140 | .165 | .691 | 0 | 326,118 |
| 2023 | .013 | .352 | .183 | .453 | 0 | 366,428 |
| 2024 | .012 | .337 | .205 | .445 | 0 | 372,382 |
| 2025 | .004 | .208 | .165 | .622 | 0 | 325,091 |
| 2026 (partial) | .006 | .214 | .185 | .595 | 0 | 245,264 |

- The shares follow the market: 2022 (bear) is 69% Downtrend, 2021 (bull) is 49% up.
- **"Strong downtrend" never fires.** The return cut is 1.73 (a 173% blended return). A fall can never be more than 100%, so no coin can reach it. See "long_share and strong" below. This needs a fix before the words ship.

**Worst market days.** The 20 days in 2018-2026 with the lowest median 1-day return among graded coins. On these days, the share of graded coins reading Downtrend or Strong downtrend:
- mean 50.6%; a majority read down on 11 of 20 days. Across all test days the share is 51.8%, so the worst days are not more "down" on average.
- It works when the fall comes during a weak market: 2022-05-11 (97.0% down, n=879), 2022-05-09 (94.1%, n=878), 2018-11-19 (91.3%, n=184), 2020-03-12 (87.6%, n=282), 2022-11-09 (85.2%, n=964), 2025-10-10 (75.0%, n=751).
- It fails on the first crash days after a bull run, because the 90-day half of the blend is still up: 2018-01-16 (5.1% down, n=99), 2018-01-30 (1.9%, n=107), 2018-02-01 (7.2%, n=111), 2018-04-25 (6.1%, n=132), 2021-02-23 (6.4%, n=488), 2021-09-07 (20.7%, n=653).

So the owner's rule ("in a market-wide fall, most coins read Downtrend") holds in a sustained fall, not on day one of a fall after a rally. That is the lag of a 2-week / 3-month blend. A shorter long window or a higher short share would react faster; that was not tested.

## long_share and strong

**long_share = 0.5.** Chosen on 2014-2017 only. Score = each read's simplest candidate's mean Spearman, averaged over 14 and 28 days:

| long_share | Trend (trend_c) | Trend quality (quality) | Risk-adjusted return (rar_a) | Sum |
|---|---|---|---|---|
| 0.5 | -0.0007 | 0.1839 | 0.0205 | 0.2038 |
| 0.67 | -0.0370 | 0.1596 | -0.0193 | 0.1033 |
| 0.8 | -0.0540 | 0.1353 | -0.0365 | 0.0449 |

All three reads pick 0.5. Every read gets better as the short window gets more weight, and 0.5 is the edge of the tested grid. Values below 0.5 were not tested. The fit years are thin (15 to 97 graded coins a year).

**strong = (return 1.731, slope 0.0205).** The 80th percentile of the absolute blended return and absolute blended slope (per day, in log price) on graded coin-days in 2014-2017 where the two agree in sign (`choose_strong`). These are dominated by the 2017 bull run (19,074 of the 33,268 fit coin-days). The return cut cannot be reached by a falling coin, so Strong downtrend is empty in every year, and Strong uptrend is rare after 2017 (0.4% to 6.8% of coin-days). A fix: cut on log return, or pick separate cuts for up and down. This is a design change to `trend/direction.py`, not made here.

## Coverage

Graded coins and graded coin-days per year (the features rows that are graded):

| Year | Coins | Coin-days |
|---|---|---|
| 2014 | 15 | 3,287 |
| 2015 | 18 | 3,970 |
| 2016 | 32 | 6,937 |
| 2017 | 97 | 19,074 |
| 2018 | 200 | 54,191 |
| 2019 | 294 | 80,021 |
| 2020 | 452 | 118,955 |
| 2021 | 782 | 217,368 |
| 2022 | 1,038 | 326,212 |
| 2023 | 1,088 | 366,723 |
| 2024 | 1,101 | 372,751 |
| 2025 | 1,949 | 327,969 |
| 2026 (to 1 Dec) | 1,079 | 251,121 |

- Every test year has at least 150 graded coins (2018 is the lowest at 200; Prism had 210 before the 90-day rule).
- Share present on graded rows: trend_a, trend_b, trend_c, quality, rar_a, base_return and base_vol are 1.000 in every year. rar_b is .969-.998 in 2018-2026 (it needs all six ratios). rar_c is .993-.999 in 2018-2026. Today's DMV pillars are .982-.999 in 2018-2025 and **.669 in 2026**, because the PIT DMV table is thinner there.
- Common coin-days (all columns of a read plus the label known), 14 days / 28 days:

| Year | Trend | Trend quality | Risk-adjusted return |
|---|---|---|---|
| 2018 | 53,812 / 53,796 | 53,812 / 53,796 | 53,693 / 53,677 |
| 2019 | 79,644 / 79,630 | 79,644 / 79,630 | 79,228 / 79,216 |
| 2020 | 118,589 / 118,589 | 118,589 / 118,589 | 116,676 / 116,676 |
| 2021 | 216,957 / 216,943 | 216,943 / 216,948 | 214,841 / 214,826 |
| 2022 | 325,737 / 325,738 | 325,737 / 325,732 | 322,828 / 322,832 |
| 2023 | 366,266 / 366,173 | 366,253 / 366,173 | 358,541 / 358,457 |
| 2024 | 372,306 / 372,255 | 372,298 / 372,215 | 366,780 / 366,729 |
| 2025 | 307,131 / 294,405 | 306,077 / 292,865 | 302,718 / 290,345 |
| 2026 | 164,588 / 161,697 | 164,014 / 160,861 | 160,028 / 157,292 |

In 2026, today's DMV pillars cover only two thirds of graded rows, so the 2026 comparison runs on about 165,000 of 251,000 coin-days.

## Data-quality findings

- **The decile spread is not usable for the return reads.** It is a mean of forward relative return, and a few bad prices dominate it. squid-grow on 2024-09-03 has a 14-day forward relative return of 3,042,493 (a 300-million-percent jump, almost surely a data error or a redenomination). The mean of fwd_rel_14 over graded 2018+ rows is 14.7 while its median is 0 and its 99th percentile is 1.14. So the Trend and Risk-adjusted return decile spreads in `year_table.csv` (for example 63.3 for plain return at 14 days) are noise. The Spearman, which the win rule uses, is rank-based and not affected. The Trend quality spreads (forward dip, bounded) are fine. A median or trimmed spread would fix this.
- The 2026 PIT DMV table is thinner (see coverage), so the 2026 baseline comparison uses fewer coins.

## What was not tested

- **The 18 pattern bins.** They are covered only inside the old-DMV baseline (today's Momentum includes them). No candidate with pattern bins was built.
- **Intraday reads.** Daily OHLCV only.
- **Fundamentals.** No real valuation data exists for most coins (on-chain covers about 5).
- long_share below 0.5 or other window lengths (the 14-day and 90-day windows were fixed). The fit scores rise toward 0.5, so a lower share might fit better.
- A "Strong" cut that a falling coin can reach (see above).
- A Trend read that leans into the reversal (for example ranking low past return high). That would be a forecast, which the spec rules out.
- Transaction costs or any trading return.
- Confidence intervals or significance tests. Per-day Spearmans are autocorrelated, so the 9-year win counts are the main evidence. The Spearmans themselves are small (|0.04| or less for the return reads).
- Robust decile spreads (median or trimmed), or cleaning extreme prices such as squid-grow.
