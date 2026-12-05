# DMV rebuild research verdict (December 2026)

## Headline

**No candidate passed the win rule; the code falls back to the baseline for all three reads.**
- **Trend:** trend_b beats plain return in 6 of 9 years at both horizons and is steadier (rank change 3.82 vs 4.39). It fails only against today's Momentum pillar (1 / 0 years). The code then falls back to plain past return (`base_return`).
- **Trend quality:** falls back to inverse past volatility (`base_vol`). The new quality read never beat it (0 of 9 years at both horizons).
- **Risk-adjusted return:** rar_c beats plain return in 7 of 9 years at both horizons and is steadier (4.15 vs 4.41). It fails only against today's Valuation pillar (3 / 3 years). The code then falls back to plain past return.

For Trend and Risk-adjusted return, the spec's fallback condition ("no candidate beats plain return") was not met: candidates did beat plain return. They lost only to today's DMV pillar, and they lost there because that pillar sits closer to zero on a bar where every return read is negative (see "Why everything fell back"). Shipping plain return in that case was a choice, not something the spec's text required.

**Owner decision (5 Dec).** After seeing this verdict, the owner chose the **honest past read**: the reads ship as descriptions of what happened, with no forecast claim. Trend = blended past-return rank; Trend quality = inverse past-volatility rank. For Risk-adjusted return, rar_c (return beyond Bitcoin's pull, the beta residual) is a distinct and steadier past read, and is a candidate meaning for Risk-adjusted return in plan 2. Otherwise Risk-adjusted return would duplicate Trend.

The second finding matters as much as the first. **Over the next 2 to 4 weeks, coins that went up the most tend to do slightly worse than the median coin.** Every return-based read has a negative mean Spearman with forward relative return (about -0.03 to -0.04). Plain return is the most negative of all. So "Trend" and "Risk-adjusted return" are descriptions of what happened, not forecasts. That fits the spec's non-goal ("predicting returns"), but the app and API docs must not suggest that a high Trend rank means the coin will keep outperforming.

Today's DMV pillars "beat" plain return in most years only because they sit closer to zero (they carry less of this reversal), not because they predict anything. See "Why everything fell back". About a third of the reversal is a one-day bounce off the shared close on day t, not a 2-4 week effect; see "Skip-a-day check". Today's Durability is worse than useless for steadiness: its Spearman with forward steadiness is negative in all 9 years.

Data: OHLCV 2013-04-28 to 2026-12-01. Graded set: Prism's graded set (`panel_0.5.parquet`) plus at least 90 days since the coin's first OHLCV row. long_share and the "strong" cuts were chosen on 2014-2017 only. Test years 2018-2026 (9 years). **2026 is partial** (to 1 Dec, and 28-day labels stop at 3 Nov). All numbers come from `trend/run.py` (`.venv-prism/bin/python -m trend.run`):
- `reports/trend/year_table.csv`: every (read, column, horizon, year);
- `reports/trend/verdict.json`: the win rule's output;
- `reports/trend/choices.json`: long_share and strong;
- `reports/trend/checks.json`: coverage, today's DMV vs plain return, direction words.

## Why everything fell back

Over the next 2 to 4 weeks, crypto shows a **short-term reversal** among graded coins. The coins that rose most over the past 2 weeks to 3 months tend to do slightly worse than the median coin next, and the coins that fell most tend to do slightly better.
- Every return-based read has a negative mean Spearman with forward relative return, at both horizons:
  - plain return -0.040 (14 days) / -0.043 (28 days);
  - the Trend candidates -0.026 to -0.040 / -0.031 to -0.043;
  - the Risk-adjusted return candidates -0.029 to -0.034 / -0.034 to -0.040.
- Plain return is negative in 8 of 9 years at 14 days and 9 of 9 at 28 days.
- The median-based decile spread says the same thing: plain return's top decile trails its bottom decile by a median 2.9 percentage points over 14 days and 4.5 over 28 days.

The win rule compares **signed** Spearman: a read "beats" another when its Spearman is higher. With every read below zero, the read closest to zero wins. Closest to zero means the read carries the least of the reversal, not that it is the best trend read.
- Today's Momentum is at -0.014 / -0.021 and today's Valuation at -0.021 / -0.032. Both sit closer to zero than any new candidate. So they "beat" every new candidate in most years, and they "beat" plain return in 6 or 7 of 9 years.
- The new candidates beat plain return in 5 to 8 years each. trend_b beats it 6 / 6 and is steadier; rar_c beats it 7 / 7 and is steadier. Against today's DMV, no candidate wins more than 4 of 9 years.
- Old DMV wins by being closer to zero, not by carrying more information. Today's Momentum is also noisy (rank change 8.48, the jumpiest read, against 4.39 for plain return); today's Valuation is not (2.57).

**This is a finding about the bar as well as about the candidates.** The spec asked each read to "line up with the next 2-4 weeks' relative performance" better than plain return. Past return lines up *against* future relative performance at this horizon. So for Trend and Risk-adjusted return, the bar rewards a read for looking less like a trend. Any honest trend read will fail it, and a static order with no information (alphabetical, say) would pass, with Spearman near 0 and rank change near 0. The code fell back to plain return even though trend_b and rar_c beat plain return and are steadier; the spec's text names only the case where no candidate beats plain return. The owner has since chosen to judge these reads as descriptions of the past (see "Owner decision (5 Dec)" above).

Trend quality is different. Its labels (forward dip and volatility) do follow the past, and every quality read is positive. It fell back for a plain reason: inverse past volatility predicts future steadiness better (0.48 against 0.26-0.28), every year.

## Skip-a-day check

The past-return feature and the forward label share one price: close on day t. Noise or a bad print in that close pushes past return up and forward return down at the same time. To size this, each read was re-scored against a label that **skips day 1**: the return over (t+1, t+h], from the row dated exactly t+1 to the same end row as the official label, minus the graded median that day. The 1-day return alone (t to t+1, relative) was scored too. Robustness only: the official year table and the verdict are unchanged.

Mean of the nine yearly Spearmans, 2018-2026, on coin-days where all seven columns and all five labels are known (`reports/trend/skip_day_check.csv`, `python -m trend.run --skip-day`). Negative years out of 9 in brackets.

| Column | Official 14d | Skip-a-day 14d | Official 28d | Skip-a-day 28d | 1 day alone |
|---|---|---|---|---|---|
| base_return (plain return) | -0.040 (8) | -0.025 (7) | -0.043 (9) | -0.032 (7) | -0.046 (9) |
| trend_a | -0.033 (9) | -0.024 (7) | -0.039 (9) | -0.033 (7) | -0.032 (9) |
| trend_b | -0.026 (8) | -0.014 (6) | -0.031 (9) | -0.023 (8) | -0.042 (9) |
| rar_c | -0.033 (7) | -0.020 (7) | -0.038 (7) | -0.029 (6) | -0.040 (9) |
| base_dmv_momentum (today) | -0.014 (8) | -0.005 (5) | -0.021 (9) | -0.014 (7) | -0.031 (9) |
| base_dmv_valuation (today) | -0.021 (9) | -0.013 (7) | -0.032 (9) | -0.027 (9) | -0.025 (9) |
| base_dmv_durability (today) | -0.023 (9) | -0.018 (7) | -0.034 (9) | -0.030 (9) | -0.018 (9) |

How much of the reversal is a one-day effect:
- Every read is negative against the 1-day return in all 9 years. Plain return's 1-day Spearman (-0.046) is larger than its 14-day one.
- Skipping day 1 cuts plain return's reversal by about 37% at 14 days (-0.040 to -0.025) and about 24% at 28 days (-0.043 to -0.032). So roughly a third of the 14-day reversal, and a quarter of the 28-day one, is a one-day bounce off close_t.
- The rest is real: plain return is still negative in 7 of 9 years at both horizons after the skip (positive only in 2022 and 2026 at 14 days).
- Today's Momentum drops to -0.005 at 14 days, about zero (negative in 5 of 9 years).
- The ordering does not change. On the skip-a-day label, trend_b beats plain return in 6 / 6 years and rar_c in 7 / 7, but against today's Momentum trend_b wins 2 / 0 and against today's Valuation rar_c wins 3 / 4. The verdict would not flip.

## How each read was judged

- **Spearman:** per day, the rank correlation between the read and the label, among graded coins (days with under 10 coins skipped). Averaged per year. The headline is the mean of the nine yearly values.
- **Labels:** Trend and Risk-adjusted return use forward relative return (the coin's return over the next 14 or 28 days minus the median graded coin's). Trend quality uses the forward dip and minus the forward volatility (the mean of the two Spearmans), so higher means steadier.
- **Fair comparison:** each read's candidates and baselines are scored only on the coin-days where all of them and the label are known.
- **Win rule:** beat both baselines on Spearman in at least 6 of 9 years at 14 days and at 28 days, and have a lower median daily rank change than plain return.
- **Rank change:** the median absolute day-to-day change in a coin's 0-100 rank, pooled over 2018-2026 on each read's 14-day common coin-days (lower is steadier).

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
| 2014 | .008 | .196 | .179 | .452 | .165 | 3,287 |
| 2015 | .009 | .310 | .195 | .444 | .043 | 3,970 |
| 2016 | .017 | .404 | .225 | .321 | .033 | 6,895 |
| 2017 | .091 | .559 | .176 | .152 | .023 | 19,052 |
| 2018 | .010 | .171 | .192 | .434 | .193 | 54,135 |
| 2019 | .002 | .303 | .176 | .450 | .069 | 79,943 |
| 2020 | .009 | .416 | .218 | .321 | .036 | 118,871 |
| 2021 | .036 | .452 | .203 | .246 | .064 | 217,113 |
| 2022 | .002 | .142 | .165 | .548 | .143 | 326,118 |
| 2023 | .005 | .359 | .183 | .427 | .026 | 366,428 |
| 2024 | .005 | .344 | .205 | .398 | .047 | 372,382 |
| 2025 | .002 | .210 | .165 | .529 | .093 | 325,091 |
| 2026 (partial) | .003 | .217 | .185 | .543 | .053 | 245,264 |

- The shares follow the market: 2022 (bear) is 69% down (Downtrend plus Strong downtrend), 2021 (bull) is 49% up.
- Over 2018-2026, 7.2% of coin-days read Strong downtrend and 0.7% read Strong uptrend. Strong downtrend peaks in the bear years 2018 (19.3%) and 2022 (14.3%).
- Strong uptrend is rare after 2017 (0.2% to 3.6% a year), because its cut was set in the 2017 bull run (see "long_share and strong").

**Worst market days.** The 20 days in 2018-2026 with the lowest median 1-day return among graded coins. On these days, the share of graded coins reading Downtrend or Strong downtrend:
- mean 50.6%; a majority read down on 11 of 20 days. Across all test days the share is 51.8%, so the worst days are not more "down" on average.
- It works when the fall comes during a weak market: 2022-05-11 (97.0% down, n=879), 2022-05-09 (94.1%, n=878), 2018-11-19 (91.3%, n=184), 2020-03-12 (87.6%, n=282), 2022-11-09 (85.2%, n=964), 2025-10-10 (75.0%, n=751).
- It fails on the first crash days after a bull run, because the 90-day half of the blend is still up: 2018-01-16 (5.1% down, n=99), 2018-01-30 (1.9%, n=107), 2018-02-01 (7.2%, n=111), 2018-04-25 (6.1%, n=132), 2021-02-23 (6.4%, n=488), 2021-09-07 (20.7%, n=653).

**The words lag at the start of a fall.** The owner's rule ("in a market-wide fall, most coins read Downtrend") holds in a sustained fall, not on day one of a fall after a rally. The 2-week half of the blend turns down at once, but the 3-month half is still up, so the blend stays up or Sideways for days or weeks. The split strong cuts do not change this: the worst-day numbers above are the same, because they count Downtrend and Strong downtrend together. A shorter long window or a higher short share would react faster; that was not tested.

## long_share and strong

**long_share = 0.5, at the edge of the grid.** Chosen on 2014-2017 only. Score = each read's simplest candidate's mean Spearman, averaged over 14 and 28 days:

| long_share | Trend (trend_c) | Trend quality (quality) | Risk-adjusted return (rar_a) | Sum |
|---|---|---|---|---|
| 0.5 | -0.0007 | 0.1839 | 0.0205 | 0.2038 |
| 0.67 | -0.0370 | 0.1596 | -0.0193 | 0.1033 |
| 0.8 | -0.0540 | 0.1353 | -0.0365 | 0.0449 |

- All three reads pick 0.5.
- Every read gets better as the short window gets more weight. 0.5 is the lowest value tested, so the best value may lie below it. Values below 0.5 were not tested.
- The fit years are thin (15 to 97 graded coins a year).

**Strong cuts, split by direction** (`choose_strong`, graded coin-days in 2014-2017, raw returns):

| Direction | Return cut | Slope cut (per day, log price) | Rows used |
|---|---|---|---|
| Up | 2.976 (a 298% blended rise) | 0.0254 | 80th percentile where blended return and slope are both > 0 |
| Down | 0.348 (a 35% blended fall) | 0.0125 | 80th percentile of the absolute values where both are < 0 |

- A coin reads Strong uptrend when its blended return and slope both reach the up cuts, and Strong downtrend when both reach the down cuts.
- Why split: a raw return can rise without limit but can fall at most 100%. The first run pooled both signs into one cut (1.731), which no falling coin could reach, so Strong downtrend was empty in every year.
- The up cut is set by the 2017 bull run: 19,074 of the 33,268 fit coin-days are from 2017. So Strong uptrend fires on only 0.7% of coin-days in 2018-2026, against 7.2% for Strong downtrend. A cut chosen on calmer years, or on log return, would fire more. That was not tested.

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

- **The decile spread uses medians.** A few bad prices made the mean useless: squid-grow on 2024-09-03 has a 14-day forward relative return of 3,042,493, almost surely a data error or a redenomination. Over graded 2018+ rows, the mean fwd_rel_14 is 14.7, while the median is 0 and the 99th percentile is 1.14. The spread is now the median label of the top decile minus the median of the bottom decile. For example, plain return's spread is -0.029 at 14 days and -0.045 at 28 days, and Trend quality's spread is +0.068 / +0.092. Spearman, rank change and the verdict are byte-for-byte the same as with the mean.
- The 2026 PIT DMV table is thinner (see coverage), so the 2026 baseline comparison uses fewer coins.

## What was not tested

- **A signed ADX.** trend_a ranks ADX(14) unsigned. ADX measures trend strength with no direction, so a coin in a strong downtrend gets a high ADX rank, and that lifts its Trend read. trend_a is therefore not a clean test of "returns plus trend tools". The computed reads were left as they are so the verdict reproduces. A signed ADX would make trend_a more like return, which is more negative under this bar, so it would still not win. Any production port must sign ADX by direction (for example ADX times the sign of +DI minus -DI).
- **The 18 pattern bins.** They are covered only inside the old-DMV baseline (today's Momentum includes them). No candidate with pattern bins was built.
- **Intraday reads.** Daily OHLCV only.
- **Fundamentals.** No real valuation data exists for most coins (on-chain covers about 5).
- long_share below 0.5 or other window lengths (the 14-day and 90-day windows were fixed). The fit scores rise toward 0.5, so a lower share might fit better.
- Strong cuts chosen on other years or on log return; long windows shorter than 90 days, which would make the words react faster at the start of a fall.
- A Trend read that leans into the reversal (for example ranking low past return high). That would be a forecast, which the spec rules out.
- Transaction costs or any trading return.
- Confidence intervals or significance tests. Per-day Spearmans are autocorrelated, so the 9-year win counts are the main evidence. The Spearmans themselves are small (|0.04| or less for the return reads).
- Cleaning extreme prices such as squid-grow from the labels (the median spread and Spearman are robust to them, so no result here depends on them).
