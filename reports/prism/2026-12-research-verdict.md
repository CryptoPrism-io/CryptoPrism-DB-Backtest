# Prism Score research verdict (December 2026, re-run after the final fix wave)

## Owner's decision (4 Dec 2026): ship 30 / 50 / 10 / 10, after the pegged-asset sweep

The owner chose the learned weights, rounded: **Liquidity 30, Volatility 50, Drawdown 10, Tail risk 10**, with every other part 0 and long_share 0.5. These numbers are from the re-run after the pegged-asset sweep:
- stablecoins, gold and commodity tokens (tokenised uranium `xu3o8` included), wrapped and staked coins, and tokenised stocks and funds are left out;
- coins whose price has stopped updating are left out;
- the rules are applied point in time.

Nothing was tuned on 2018–2026 (`reports/prism/walkforward_m2_final_30_50_10_10.csv`, `walkforward_all.csv`).

| Mean 2018–2026 | auc_crash | auc_death | Median daily rank change | Bottom-decile crash / death | Top-decile crash / death |
|---|---|---|---|---|---|
| Final (30/50/10/10) | 0.690 | 0.742 | 0.769 | 65.1% / 23.5% | 25.4% / 1.1% |
| M3 (learned, out-of-sample) | 0.687 | 0.738 | 0.860 | 64.9% / 22.8% | 25.5% / 1.5% |
| M2 (45/35/10/10) | 0.659 | 0.807 | 0.758 | 62.1% / 26.7% | 28.0% / 0.7% |
| M0 (today's score) | 0.477 | 0.507 | 6.358 | 45.8% / 7.6% | 49.6% / 7.0% |

- **Wins against M0:** the final weights beat it in 9 of 9 years on both crash and death, with stable ranks.
- **Against M3:** they match it on crash (0.690 vs 0.687) and on death (0.742 vs 0.738), with steadier ranks.
- **M3's learned weights** now average Liquidity .292, Volatility .485, Drawdown .115 and Tail risk .093, so 30/50/10/10 is their rounding.
- **Winners under the win rule:** M1, M2, M3 and M5. M4 beats M0 every year but now fails the stability rule (its ranks move about as much as M0's).
- **Caveat:** these weights are rounded from M3's learned means, which were computed over the test years, so their own numbers are not independent evidence. M3's per-year learned weights are the clean evidence, and the plan-2 shadow run is the forward test.

**Latest day (2026-12-01).**
- **Graded:** 747 of 1,000 listed coins. Bands: 0–39: 299, 40–69: 224, 70–100: 224.
- **Big coins:** bitcoin 98.7, bnb 98.3, solana 97.1, ethereum 96.3, dogecoin 95.9, xrp 95.2.
- **Pegged coins:** no stablecoin or gold token is graded (tether-gold, pax-gold, solstice-eusx and fidelity-digital-dollar all show not graded).
- **Exchange tokens stay graded** (htx, mx-token, sun-token, tron and others rank near the top because their exchanges steady their prices). This is the owner's decision of 4 Dec 2026: they are real coins.

The sections below are the verdict as written before this decision. Where they recommend M2 at 45/35/10/10, this decision supersedes them.

**The out-of-sample evidence is M3**, whose weights are learned before each test year: mean auc_crash 0.693, auc_death 0.729, beats M0 in 9 of 9 years on both outcomes, rank change 0.805. M3's learned weights now settle on Volatility .4890, Liquidity .2848, Drawdown .1235 and Tail risk .0891 (mean over the nine fits).

**Flag for the owner (R23): M3's weights moved away from M2's.** Against the owner's 45/35/10/10, M3 now gives Liquidity .2848 (-.165) and Volatility .4890 (+.139). Both moves are larger than 0.10. The owner's weights are kept as set and are not re-chosen here; the owner should decide whether M2's weights should follow.

**Recommendation: ship M2 (fixed Liquidity 45, Volatility 35, Drawdown 10, Tail risk 10, long_share 0.5) as the readable version, subject to the owner's R23 decision.** M2 still beats M0 in 9 of 9 years on both outcomes and wins under both rules (auc_crash 0.663, auc_death 0.802). But it no longer ties M3: M3 is ahead on crash in all 9 years (mean gap 0.030) and M2 is ahead on death in all 9 years (mean gap 0.073). The owner chose M2's weights after seeing the earlier 2018-2026 results, so M2's own numbers are not independent evidence. The four-week shadow run in plan 2 is M2's forward test. Drop today's score: M0 is at chance on death (0.507) and slightly inverse on crash (0.478).

What changed since the first verdict (all from the fix wave, nothing tuned on 2018+):
- **R19:** a coin whose trailing 30-day median daily volume is under $10,000 on day t is not graded that day, in every method, and is not used for training.
- **R20:** one 180-day embargo; each test year now trains on one more year of data.
- **R21:** Liquidity needs 20 rows in its 30-day window, and a coin needs 30 days of history.
- **R22:** which coins are graded does not depend on the weights.
- giggle-fund, neuralai, neur-sh and neurahub are no longer excluded.

The fit-year blend choice moved from long_share 0.8 to 0.5. M2 and M3 no longer tie. M4 no longer wins under the 2019-2026 rule. Death AUCs fell for every fitted method. The Liquidity claim is weaker (see below).

Data: OHLCV 2013-04-28 to 2026-12-01, the PIT DMV table, and the on-chain and news tables. Test years are 2018-2026. Each test year Y is fitted only on rows with date + 180 days < 1 Jan Y, so the last 2019 training date is 2018-07-04. All results come from `prism/run_research.py`:
- reports/prism/walkforward_all.csv (M0-M5, with M2 at the owner's weights);
- walkforward_m0_m5.csv (the same without M2);
- walkforward_single_parts.csv, m3_weights_by_year.csv and m5_flag_share_by_year.csv;
- wins.csv, death_by_cause.csv and coverage_*.csv;
- top_volume_kept.csv, blend_choice.json and run_log.json.

Statistics used throughout:
- **AUC:** the per-day AUC of -grade against the label, averaged over the year's days. The headline is the mean over 2018-2026, and 0.5 is chance.
- **Rank change:** each year's median absolute day-to-day change in a coin's percentile rank, among coins graded on consecutive days. The headline is the median over the nine test years, which is what the win rule compares.
- **Weights:** shown to 4 decimals.

## Which methods win
Win rule: beat M0's AUC in at least 6 of 9 years on both crash and death, and have a rank change no larger than M0's. Sensitivity: only 2019-2026, at least 5 of 8 (so 2018's thin 210 coins cannot decide it).
```
method  all: crash/9  all: death/9  all: stable  all: WINS  2019+: crash/8  2019+: death/8  2019+: stable  2019+: WINS
    M1             9             9         True       True               8               8           True         True
    M2             9             9         True       True               8               8           True         True
    M3             9             9         True       True               8               8           True         True
    M4             9             9         True       True               8               8          False        False
    M5             9             9         True       True               8               8           True         True
```
M1, M2, M3 and M5 win under both rules. **M4 wins only the all-years rule, and only just on stability**: its rank change is 6.158 against M0's 6.190. Over 2019-2026 it is less stable than M0, so it fails that rule. How much (means over 2018-2026; rank change as defined above):
```
        auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  rank_change  spearman  crash_bottom  crash_top  death_bottom  death_top
method
M0          0.478      0.507               0.513              0.544             0.487        6.190    -0.017         0.456      0.490         0.076      0.070
M1          0.604      0.663               0.661              0.741             0.632        3.748     0.235         0.583      0.333         0.174      0.031
M2          0.663      0.802               0.784              0.799             0.802        0.734     0.330         0.620      0.272         0.267      0.010
M3          0.693      0.729               0.721              0.753             0.704        0.805     0.402         0.649      0.242         0.226      0.020
M4          0.679      0.762               0.731              0.773             0.764        6.158     0.355         0.640      0.253         0.239      0.022
M5          0.611      0.831               0.809              0.806             0.856        0.752     0.217         0.579      0.317         0.291      0.007
```
(auc_death_silence averages only the 7 years that have silence deaths; see the death section.)
- M0 (today): AUC 0.478 crash, 0.507 death. Top-decile coins crashed 49.0% of the time against 45.6% for the bottom decile, so a high M0 grade still means slightly more crash risk.
- M1 (equal weights of nine parts): +0.126 auc_crash and +0.156 auc_death over M0.
- M3 (logistic, learned): the best crash AUC (0.693) and the best Spearman with the forward drawdown (0.402).
- M2 (owner's fixed weights): the best death AUC among the readable methods (0.802). Its bottom-decile death rate is 26.7% against 1.0% for the top decile, and it is the steadiest method (rank change 0.734).
- M4 (boosted): crash 0.679 and death 0.762, but its ranks swing as much as M0's (rank change 6.158, about 8 times M2's).
- M5 (survival): the best death AUC (0.831) but weak on crash (0.611). It breaks down again in 2025-2026: crash AUC 0.505 and 0.579, and Spearman -0.009 and 0.076.

## M2 against M3 (the simplicity question)
```
      auc_crash_M2  auc_crash_M3  auc_death_M2  auc_death_M3  rank_change_M2  rank_change_M3
year
2018         0.609         0.622         0.862         0.808           1.003           0.866
2019         0.652         0.673         0.896         0.789           0.816           1.493
2020         0.683         0.695         0.864         0.850           0.743           0.637
2021         0.663         0.696         0.765         0.718           0.818           0.781
2022         0.667         0.703         0.828         0.732           0.629           0.683
2023         0.709         0.726         0.792         0.694           0.681           0.917
2024         0.689         0.723         0.769         0.685           0.678           0.945
2025         0.624         0.689         0.737         0.693           0.667           0.726
2026         0.667         0.709         0.702         0.588           0.734           0.805
```
- **Crash:** M3 is ahead in 9 of 9 years. The mean gap is 0.030 (0.693 vs 0.663), and the largest is 0.065 in 2025.
- **Death:** M2 is ahead in 9 of 9 years. The mean gap is 0.073 (0.802 vs 0.729), and the largest is 0.114 in 2026.
- **Rank change:** 0.734 (M2) vs 0.805 (M3). M2 is steadier in 6 of 9 years.

These gaps are not a tie. M2 trades about 0.03 of crash AUC for about 0.07 of death AUC, because it puts 45% on Liquidity where M3 now puts 28%. Neither method wins clearly on both outcomes.

Caveat: the owner set M2's weights after looking at the earlier run's M3 weights and single-part results over 2018-2026. M2's death advantage is therefore not a clean out-of-sample result. In the first run, M2 was supported by matching M3. It no longer matches, so M2 now stands on two things: it wins the plan's rule against M0 in every year, and its why-sentence is a plain weighted average. The clean evidence for any weighting is M3's.

## Recommended method
Ship M2 as the readable version, and put the R23 weight question to the owner first.

Evidence order:
1. M3 is the clean out-of-sample result.
2. M2 is a readable fixed-weight score chosen by the owner after seeing results. It beats M0 and M1 on both outcomes in every year, but it is no longer equivalent to M3.

Plan rule: among winners, prefer the one whose why-sentence traces to contributions; if two win, take the simpler unless the other wins clearly. M3 does not win clearly over M2: it is better on crash and worse on death. M5 is better on death (+0.029 over M2) but much worse on crash (-0.052). M4 fails the 2019-2026 rule. The simplest strong method is therefore still M2. Its weights are the open question: M3's learned mix is now about Volatility 49 / Liquidity 28 / Drawdown 12 / Tail risk 9. Any new M2 weights would be another owner choice made after seeing results, so they would need the same caveat and the shadow run as their test. Forward test: the four-week shadow run in plan 2.

## Final parts and weights
- Liquidity 45
- Volatility 35
- Drawdown 10 (30-day and 180-day blended, long_share 0.5)
- Tail risk 10
- Core rule unchanged: (Durability or Drawdown) and Liquidity and (Volatility or Tail risk). Presence and the core rule read every part, whatever the weights (R22). A run with only these four keys grades exactly the same coins as the zero-padded weights; this was checked on the real panel for 2019 and 2025, with identical AUCs and coin counts.
- Not graded (status `not_graded`):
  - trailing 30-day median daily volume under $10,000 on the day ("too thin to trade");
  - under 30 days since the first OHLCV row;
  - the core rule fails.
- Daily rank among graded coins, rescaled 0 to 100 (grade() re-ranks).

## Liquidity and death, restated with the R19 robustness numbers
The first verdict said Liquidity alone predicts death with AUC 0.911. Part of that came from the label and the part sharing one input: daily volume. A coin already under the $10,000 floor on day t had both the bottom Liquidity rank and a near-certain "volume death". R19 removes those rows from grading in every method, and from training. The plain result:

- **Most deaths are volume deaths.** Death by cause among graded rows with a known label:
  ```
  year  deaths  silence only  volume only  both
  2018    4828             0         4702   126
  2019    8061             0         8016    45
  2020    6375             0         6375     0
  2021    9586             0         9586     0
  2022   18349             0        18324    25
  2023   21979            18        21961     0
  2024   31135           495        30504   136
  2025   38398         25717        11119  1562
  2026    6065          2730         3200   135
  ```
  - Over 2018-2026: 144,776 deaths, of which 78.6% are volume-only, 20.0% silence-only and 1.4% both.
  - Before 2025, silence deaths are under 3% of deaths every year (0 in 2020 and 2021).
  - 2025 is the exception (71% involve silence), at the same time as the 2025 jump in coins leaving the table (left_list .246). So "death" here mostly means "the coin's 30-day median volume fell below $10,000 within 180 days".
- **Liquidity alone, after R19:**
  - auc_death 0.842 (was 0.911);
  - 0.810 on rows at least twice the floor on day t ($20,000);
  - 0.887 for volume deaths;
  - 0.760 for silence deaths.
  - It is still the strongest single part for death, but some of that is volume persisting, not a separate health signal.
  - It is still at chance for crash (0.522).
- **auc_death on rows above the floor on day t equals auc_death for every method and every year.** After R19 every graded row is above the floor, so this column now only confirms that R19 is applied. The informative robustness column is twice the floor: M2 0.784 (vs 0.802 overall), M3 0.721 (vs 0.729), M5 0.809 (vs 0.831).
- **Death AUC by cause** (means over the years that have that cause):

  | method | volume deaths | silence deaths (7 years) |
  |---|---|---|
  | M2 | 0.802 | 0.799 |
  | M3 | 0.704 | 0.753 |
  | M5 | 0.856 | 0.806 |

  - Silence-death AUCs swing a lot between years because some years have very few silence deaths. 2023 has 18 such rows, and there M3 scores 0.299 and M2 0.504.

## Parts that never helped (remove or park)
Single-part results, mean 2018-2026:
```
                      auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  n_coins
method
Volatility                0.708      0.612               0.616              0.655             0.575  945.778
Tail risk                 0.674      0.631               0.636              0.755             0.591  824.667
Drawdown                  0.600      0.570               0.577              0.675             0.522  945.778
Liquidity                 0.522      0.842               0.810              0.760             0.887  945.778
News tone                 0.516        NaN                 NaN                NaN               NaN   22.000
Momentum                  0.488      0.515               0.524              0.540             0.498  936.889
Durability                0.484      0.548               0.551              0.585             0.530  936.889
Risk-adjusted return      0.476      0.500               0.503              0.540             0.482  936.889
On-chain health           0.462        NaN                 NaN                NaN               NaN    1.222
```
- **Durability, Momentum, Risk-adjusted return.**
  - Crash AUC is 0.476-0.488, at chance or worse, and death AUC is 0.500-0.548.
  - M3's weights for them, exactly:
    - Momentum: 0 in every year.
    - Durability: .0298 (2019), .0185 (2020), .0159 (2026); 0 in the other six years.
    - Risk-adjusted return: .0082 (2023), .0069 (2024), .0114 (2025), .0079 (2026); 0 in 2018-2022.
  - The largest of these is under 0.03, against Volatility's 0.42-0.52.
  - Remove them from the score. They are exactly the inputs of today's M0, which explains why M0 is at chance.
- **On-chain health, News tone.** These are too sparse to test: on average 1 and 22 coins are graded, with 0% presence before 2024. M3 gives On-chain health 0 every year and News tone 0 except .0237 in 2026. They are not shown to be useless, just unmeasurable. Park them until coverage exists, and do not weight them.
- **Drawdown** alone is weak (crash 0.600, death 0.570) but earns 10 points in M2 and .1235 on average in M3 (from .0413 in 2020 to .2540 in 2019).

M3's learned weights per year (4 decimals):
```
year  Durability  Momentum  Drawdown  Tail risk  Volatility  Liquidity  Risk-adj  On-chain  News tone
2018      0.0000       0.0    0.0552     0.1646      0.4158     0.3645    0.0000       0.0     0.0000
2019      0.0298       0.0    0.2540     0.0844      0.4707     0.1610    0.0000       0.0     0.0000
2020      0.0185       0.0    0.0413     0.0683      0.4699     0.4020    0.0000       0.0     0.0000
2021      0.0000       0.0    0.0869     0.1006      0.4790     0.3334    0.0000       0.0     0.0000
2022      0.0000       0.0    0.1214     0.1007      0.5165     0.2614    0.0000       0.0     0.0000
2023      0.0000       0.0    0.1646     0.0792      0.5123     0.2357    0.0082       0.0     0.0000
2024      0.0000       0.0    0.1587     0.0560      0.5072     0.2712    0.0069       0.0     0.0000
2025      0.0000       0.0    0.1089     0.0862      0.5124     0.2811    0.0114       0.0     0.0000
2026      0.0159       0.0    0.1202     0.0618      0.5176     0.2529    0.0079       0.0     0.0237
mean      0.0071       0.0    0.1235     0.0891      0.4890     0.2848    0.0038       0.0     0.0026
owner     0            0      0.10       0.10       0.35       0.45      0         0       0
```
The first run's means were Liquidity .4600, Volatility .3892, Drawdown .0830 and Tail risk .0653. The likely cause of the shift is R19: the thin coins at the bottom of Liquidity, which made up most volume deaths, are no longer ranked or trained on. This was not isolated by a separate run.

## Why the $10,000 volume floor and why long_share 0.5
- **$10,000**: a coin trading under $10,000 a day cannot be bought or sold in any useful size. The floor was fixed before any result and is not tuned. It is used in two places, in the same way:
  - **Death by volume** fires when, on some day d from t+30 to t+180, the median daily volume over the 30 calendar days ending at d is under $10,000 (with at least 20 rows in that window). A median under $10,000 means about half of those 30 days were low, not all of them. It is not "30 consecutive days".
  - **Not graded** (R19): the same trailing 30-day median, on day t itself.
- **long_share 0.5**: chosen by the rule, the best mean M1 auc_crash on fit years 2014-2017 only:
  - 0.5 gives 0.592376;
  - 0.67 gives 0.590745;
  - 0.8 gives 0.589150.

  The first run chose 0.8, by 0.00002. After R19 and R21 removed thin and young rows from the fit years, 0.5 is best by 0.0016. This is still a near tie, so the ratio barely matters; 0.5 is used because the rule picked it. No 2018+ result was used.

## Data-quality findings
- **giggle-fund (GIGGLE) is fixed.** It is a real coin that the "-fund" rule excluded; it is now graded on 393 days. The same review found three more real coins caught by the "EUR" symbol rule: neuralai (NEURAL), neur-sh (NEUR) and neurahub (NEURA). All four are explicit allow-list entries in `prism/universe.py`, each with its reason. neurahub stays ungraded because its volume is under the floor.
- **Exclusion is decided once per slug**, from its most frequent symbol. 34 of 3,714 slugs have more than one symbol, and 2 had mixed row-by-row exclusion before: frax-share is now kept and neuralai is allow-listed. Using the most frequent symbol over the whole history is a small look-ahead in the universe (it can use symbols from after day t); it affects at most those 34 slugs.
- **Likely wash or bad volume, partly handled by R21:**
  - agentlisa (29 days of data, median volume $2.1B) and creditlink (23 days, $1.8B) are no longer graded on any day, because they never reach 30 days of history.
  - concrete ($951M median, 59 days) is still graded on 29 days with a Liquidity rank of about 99.6, and is still 5th by median volume among kept slugs.
  - R21 stops very short wash listings, not longer ones.
- **The universe shrank.** R19 removes 2,805-42,965 rows a year in 2018-2026 as too thin, and R21 removes 837-39,426 as too new (coverage_coins.csv). Graded coins per year fall slightly, e.g. 2018 from 219 to 210 and 2025 from 2,411 to 2,205.
- **On-chain and news are too sparse to help**: presence is 0% through 2023, at most 4.5% in 2026.
- **M5 weakens in 2025-2026**: crash AUC 0.505 and 0.579, Spearman -0.009 and 0.076. Its missing-flag features carry 15.3% (2025) and 20.1% (2026) of its coefficient mass, against 1.6-10.0% in 2018-2024, which is likely a short-history proxy.
- **M0 still ranks slightly inversely on crash**: top-decile crash 49.0% against 45.6% in the bottom decile (mean over years).
- **2018 is thin**: 210 graded coins, below the plan's 300 guard. The owner kept it. The verdict is the same with or without it for M1, M2, M3 and M5; M4 fails only the 2019-2026 rule.
- **Loader**: these counts were recorded from the Task 2 pull and are not recomputed by the run. 7,931 duplicate 2025 OHLCV rows were dropped. Zero slugs are "NA", "null" or NaN, and the CSV loader now reads slug and symbol as text, so such a slug would survive.

## Coverage
Graded coins per year (graded rows) and rows not graded, by first failing check:
```
year  coins  graded_rows    rows  pegged  too_thin  too_new  core_missing
2014     16         3734    6669       0      2575      341            19
2015     18         4030    9733     304      5253      127            19
2016     34         7448   13575     366      5320      376            65
2017    113        22659   27800     365      2507     2205            64
2018    210        59711   66645    1255      2805     2826            48
2019    308        85426  103011    2696     11803     3008            78
2020    500       130136  153534    3824     13412     6016           146
2021    857       238781  268508    6631     12661    10240           195
2022   1069       344399  382370    8259     23296     6209           207
2023   1102       375734  418541    9246     32220     1018           323
2024   1118       379577  433254    9498     42965      837           377
2025   2205       386624  484029   17472     32761    39426          7746
2026   1143       266870  332568   40475     10141     5925          9157
```
No 2013 row is graded: the source records 0 volume on most 2013 rows (median 0), so 1,575 of the 1,755 rows are under the floor and the other 180 fail another check (mostly under 30 days of history).

Share of each part present (graded rows). Drawdown, Volatility and Liquidity are 1.000 in every year, because the core rule needs them.
| year | Durability = Momentum = Risk-adj | Tail risk | On-chain | News |
|---|---|---|---|---|
| 2014 | .905 | .828 | 0 | 0 |
| 2015 | .909 | .978 | 0 | 0 |
| 2016 | .951 | .880 | 0 | 0 |
| 2017 | .984 | .774 | 0 | 0 |
| 2018 | .994 | .853 | 0 | 0 |
| 2019 | .996 | .905 | 0 | 0 |
| 2020 | .997 | .887 | 0 | 0 |
| 2021 | .998 | .880 | 0 | 0 |
| 2022 | .999 | .937 | 0 | 0 |
| 2023 | .999 | .986 | 0 | 0 |
| 2024 | .999 | .991 | 0 | .029 |
| 2025 | .981 | .783 | 0 | .031 |
| 2026 | .672 | .906 | .007 | .045 |

Durability, Momentum and Risk-adjusted return fall to .672 in 2026 because the PIT DMV table is thinner there (222,584 rows vs 332,568 OHLCV).

Label shares among graded rows with a known label:
| year | crash | death_180 | left_list_180 |
|---|---|---|---|
| 2014 | .765 | .263 | 0 |
| 2015 | .239 | .196 | 0 |
| 2016 | .235 | .173 | 0 |
| 2017 | .609 | .018 | .004 |
| 2018 | .773 | .081 | .001 |
| 2019 | .436 | .094 | 0 |
| 2020 | .376 | .049 | 0 |
| 2021 | .614 | .040 | 0 |
| 2022 | .456 | .053 | 0 |
| 2023 | .207 | .058 | 0 |
| 2024 | .447 | .082 | .004 |
| 2025 | .413 | .099 | .246 |
| 2026 | .260 | .048 | .088 |

Death shares are lower than in the first run (e.g. 2019 .094 vs .194), because coins already under the floor on day t are no longer graded.

## Per-year metrics, all six methods
auc_death_2x_floor = rows at least twice the floor on day t. Silence AUC is NaN in years without silence deaths. rank_change is the year's median.
```
M0
 year  auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman  rank_change  n_coins  n_days
 2018      0.459      0.517               0.538              0.477             0.517              0.782           0.810              0.090           0.085    -0.066        7.622      209     365
 2019      0.506      0.494               0.486              0.178             0.494              0.464           0.473              0.111           0.107    -0.015        6.190      307     365
 2020      0.453      0.511               0.525                NaN             0.511              0.377           0.455              0.047           0.046    -0.048        6.006      499     366
 2021      0.483      0.522               0.513                NaN             0.522              0.629           0.636              0.049           0.031    -0.016        5.934      856     365
 2022      0.508      0.474               0.486              0.483             0.474              0.495           0.513              0.053           0.072     0.029        6.339     1068     365
 2023      0.474      0.506               0.502              0.953             0.506              0.220           0.266              0.065           0.060    -0.022        6.132     1101     365
 2024      0.495      0.495               0.496              0.572             0.493              0.454           0.459              0.086           0.096     0.022        6.424     1117     366
 2025      0.488      0.519               0.529              0.564             0.415              0.446           0.454              0.114           0.083     0.004        6.422     2199     360
 2026      0.433      0.523               0.538              0.584             0.455              0.236           0.345              0.065           0.055    -0.044        5.922     1076     222

M1
 year  auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman  rank_change  n_coins  n_days
 2018      0.572      0.702               0.713              0.712             0.702              0.811           0.720              0.200           0.023     0.151        4.636      210     365
 2019      0.612      0.718               0.721              0.583             0.718              0.572           0.310              0.288           0.019     0.223        3.759      308     365
 2020      0.592      0.725               0.727                NaN             0.725              0.535           0.288              0.142           0.005     0.241        3.582      500     366
 2021      0.607      0.662               0.640                NaN             0.662              0.756           0.494              0.106           0.010     0.239        3.704      857     365
 2022      0.632      0.638               0.647              0.794             0.638              0.629           0.358              0.134           0.032     0.273        3.819     1069     365
 2023      0.620      0.646               0.625              0.836             0.646              0.350           0.099              0.136           0.032     0.272        3.682     1102     365
 2024      0.636      0.630               0.619              0.792             0.628              0.631           0.274              0.188           0.056     0.299        3.748     1118     366
 2025      0.598      0.663               0.671              0.730             0.507              0.562           0.294              0.253           0.044     0.213        3.937     2205     360
 2026      0.565      0.583               0.586              0.741             0.459              0.398           0.163              0.119           0.054     0.201        2.645     1143     243

M2
 year  auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman  rank_change  n_coins  n_days
 2018      0.609      0.862               0.858              0.918             0.862              0.841           0.655              0.348           0.000     0.270        1.003      210     365
 2019      0.652      0.896               0.894              0.901             0.896              0.613           0.214              0.463           0.000     0.309        0.816      308     365
 2020      0.683      0.864               0.850                NaN             0.864              0.638           0.243              0.222           0.000     0.385        0.743      500     366
 2021      0.663      0.765               0.736                NaN             0.765              0.782           0.409              0.169           0.004     0.358        0.818      857     365
 2022      0.667      0.828               0.810              0.990             0.828              0.639           0.299              0.249           0.005     0.329        0.629     1069     365
 2023      0.709      0.792               0.763              0.504             0.793              0.399           0.065              0.241           0.020     0.403        0.681     1102     365
 2024      0.689      0.769               0.747              0.799             0.771              0.671           0.221              0.311           0.026     0.384        0.678     1118     366
 2025      0.624      0.737               0.727              0.722             0.757              0.567           0.238              0.261           0.015     0.241        0.667     2205     360
 2026      0.667      0.702               0.675              0.758             0.681              0.432           0.104              0.141           0.021     0.287        0.734     1143     243

M3
 year  auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman  rank_change  n_coins  n_days
 2018      0.622      0.808               0.800              0.874             0.808              0.852           0.654              0.298           0.000     0.304        0.866      210     365
 2019      0.673      0.789               0.806              0.825             0.789              0.614           0.203              0.344           0.006     0.360        1.493      308     365
 2020      0.695      0.850               0.836                NaN             0.850              0.657           0.235              0.213           0.000     0.410        0.637      500     366
 2021      0.696      0.718               0.694                NaN             0.718              0.801           0.377              0.149           0.007     0.409        0.781      857     365
 2022      0.703      0.732               0.732              0.957             0.732              0.676           0.265              0.204           0.012     0.405        0.683     1069     365
 2023      0.726      0.694               0.675              0.299             0.695              0.440           0.052              0.188           0.048     0.467        0.917     1102     365
 2024      0.723      0.685               0.671              0.799             0.685              0.694           0.158              0.258           0.037     0.460        0.945     1118     366
 2025      0.689      0.693               0.695              0.735             0.593              0.601           0.162              0.265           0.021     0.381        0.726     2205     360
 2026      0.709      0.588               0.579              0.780             0.464              0.510           0.074              0.118           0.049     0.418        0.805     1143     243

M4
 year  auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman  rank_change  n_coins  n_days
 2018      0.622      0.780               0.770              0.695             0.780              0.843           0.669              0.222           0.010     0.254        6.158      210     365
 2019      0.638      0.739               0.751              0.715             0.739              0.604           0.258              0.284           0.011     0.291        8.846      308     365
 2020      0.661      0.827               0.789                NaN             0.827              0.590           0.240              0.219           0.004     0.330        8.551      500     366
 2021      0.666      0.762               0.717                NaN             0.762              0.769           0.393              0.179           0.012     0.349        7.136      857     365
 2022      0.677      0.805               0.759              0.980             0.805              0.659           0.280              0.257           0.018     0.347        6.491     1069     365
 2023      0.724      0.732               0.685              0.710             0.732              0.462           0.064              0.213           0.045     0.444        6.006     1102     365
 2024      0.714      0.741               0.697              0.796             0.742              0.673           0.153              0.317           0.051     0.433        4.900     1118     366
 2025      0.686      0.738               0.716              0.716             0.781              0.621           0.151              0.269           0.017     0.365        3.819     2205     360
 2026      0.720      0.732               0.692              0.802             0.709              0.543           0.069              0.193           0.033     0.380        2.419     1143     243

M5
 year  auc_crash  auc_death  auc_death_2x_floor  auc_death_silence  auc_death_volume  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman  rank_change  n_coins  n_days
 2018      0.607      0.868               0.867              0.921             0.868              0.832           0.660              0.347           0.000     0.265        1.789      210     365
 2019      0.636      0.897               0.890              0.884             0.897              0.584           0.209              0.477           0.001     0.277        1.404      308     365
 2020      0.639      0.882               0.865                NaN             0.882              0.606           0.277              0.243           0.000     0.293        0.968      500     366
 2021      0.610      0.801               0.770                NaN             0.801              0.751           0.454              0.186           0.003     0.271        0.942      857     365
 2022      0.631      0.862               0.838              0.994             0.862              0.615           0.323              0.268           0.003     0.253        0.736     1069     365
 2023      0.665      0.844               0.811              0.713             0.844              0.360           0.090              0.275           0.010     0.291        0.703     1102     365
 2024      0.625      0.835               0.807              0.779             0.838              0.625           0.295              0.365           0.012     0.240        0.661     1118     366
 2025      0.505      0.726               0.704              0.648             0.887              0.481           0.391              0.280           0.014    -0.009        0.701     2205     360
 2026      0.579      0.763               0.733              0.704             0.827              0.356           0.159              0.180           0.020     0.076        0.752     1143     243
```

## What was not tested
- Any other weights for M2. The owner's set was run once, with no search, and was not tested on a period the owner had not seen. Re-weighting M2 after R23 is an owner decision and was not run.
- Transaction costs, holding a portfolio by grade, or any trading return. Only crash (-50% within 90 days) and death within 180 days were scored.
- Other label definitions or thresholds (the -50% crash line, the 0.2 x peak silence rule, the $10,000 floor). Twice the floor is reported as a robustness view only.
- Which fix moved M3's weights (R19, R20 or R21); no ablation run was made.
- On-chain and news value once their coverage grows.
- Survivorship in the source: coins that never entered the table cannot appear; delisted coins appear only as far as the table tracked them.
- Uncertainty: no confidence intervals or significance tests. Per-day AUCs are strongly autocorrelated, so the 9-year win counts are the main evidence. 2014-2017 had at most 113 graded coins a year. Silence-death AUCs rest on very few deaths in most years.
- Different universes (market-cap tiers), and the exclusion list beyond the four allow-listed coins (e.g. unstable-coin-sol, USDUC, is excluded by the "USD" symbol rule; it was not reviewed).
- Re-fitting M3, M4 and M5 with tuned settings; all used defaults and one seed.
- The notebook notebooks/prism_research.ipynb still shows the first run's coverage; the coverage_*.csv files above replace it.
