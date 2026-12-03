# Prism Score research verdict (December 2026)

**The out-of-sample evidence is M3**, whose weights are learned before each test year: mean auc_crash 0.658, auc_death 0.835, beats M0 in 9 of 9 years on both outcomes, and is the steadiest method (median rank change 0.50). M3's learned weights settle on Liquidity about .46, Volatility about .39, Drawdown about .08 and Tail risk about .07, with the DMV parts (Durability, Momentum, Risk-adjusted return) at 0 in every year.

**Recommendation: ship M2 (fixed Liquidity 45, Volatility 35, Drawdown 10, Tail risk 10, long_share 0.8) as the readable version of M3.** It ties M3 (auc_crash 0.658, auc_death 0.837) and beats M0 in 9 of 9 years. But the owner chose M2's weights after seeing the 2018-2026 results, so M2's own numbers are not independent evidence; the tie with M3 is what supports it. The four-week shadow run in plan 2 is M2's forward test. Drop today's score: M0 ranks coins slightly inversely.

Data: OHLCV 2013-04-28 to 2026-12-01, PIT DMV table, on-chain and news tables. Test years 2018-2026, each fitted only on data whose 180-day label window ends before the test year. All results: reports/prism/walkforward_all.csv (six methods: M0, M1, M2, M3, M4, M5; the first five are unchanged from walkforward_m0_m5.csv, M2 was appended). M2's weights came from the owner after seeing M1/M3/single-part results (see caveat below).

## Which methods win
Win rule: beat M0's AUC in at least 6 of 9 years on both crash and death, and be at least as stable. Sensitivity: only 2019-2026, at least 5 of 8 (so 2018's thin 219 coins cannot decide it).
```
method  all: crash/9  all: death/9  all: stable  all: WINS  2019+: crash/8  2019+: death/8  2019+: stable  2019+: WINS
    M1             9             9         True       True               8               8           True         True
    M2             9             9         True       True               8               8           True         True
    M3             9             9         True       True               8               8           True         True
    M4             9             9         True       True               8               8           True         True
    M5             8             9         True       True               7               8           True         True
```
All five win under both rules. The verdict is the same with or without 2018. How much (means over 2018-2026; 0.5 AUC = chance):
```
        auc_crash  auc_death  spearman_grade_vs_fwd_dd  median_daily_rank_change  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top
method                                                                                                                                                
M0          0.474      0.479                    -0.022                     6.217              0.457           0.496              0.116           0.139
M1          0.603      0.663                     0.234                     3.428              0.589           0.340              0.307           0.059
M2          0.658      0.837                     0.320                     0.522              0.625           0.276              0.540           0.010
M3          0.658      0.835                     0.322                     0.500              0.628           0.274              0.539           0.010
M4          0.654      0.888                     0.302                     3.365              0.566           0.257              0.658           0.020
M5          0.594      0.893                     0.178                     0.657              0.579           0.339              0.616           0.009
```
- M0 (today): AUC 0.474 crash, 0.479 death. Slightly worse than chance. Top-decile coins crashed 49.6% of the time against 45.7% for the bottom decile, so a high M0 grade means slightly MORE crash risk.
- M1 (equal weights of nine parts): +0.13 auc_crash and +0.18 auc_death over M0. Already a clear win.
- M2 and M3: +0.18 auc_crash and +0.36 auc_death over M0; bottom-decile death rate 54% versus 1% for the top decile; rank change 0.5 (M0: 6.2).
- M4 (boosted): best of the tree/linear group on death (0.888) but no better on crash (0.654), and ranks swing a lot (rank change 3.4).
- M5 (survival): best death AUC (0.893) but weakest on crash (0.594), and it breaks down in 2025-2026 (crash AUC 0.484 and 0.527, negative Spearman).
## M2 against M3 (the simplicity question)
```
      auc_crash_M2  auc_death_M2  median_daily_rank_change_M2  auc_crash_M3  auc_death_M3  median_daily_rank_change_M3
year                                                                                                                  
2018         0.596         0.889                        0.662         0.582         0.922                        0.641
2019         0.666         0.913                        0.506         0.663         0.915                        0.448
2020         0.690         0.887                        0.572         0.686         0.899                        0.512
2021         0.656         0.829                        0.610         0.650         0.838                        0.494
2022         0.666         0.866                        0.426         0.663         0.870                        0.368
2023         0.711         0.842                        0.449         0.721         0.808                        0.445
2024         0.671         0.817                        0.441         0.687         0.781                        0.602
2025         0.605         0.755                        0.495         0.612         0.749                        0.483
2026         0.658         0.731                        0.535         0.663         0.730                        0.507
```
Means: auc_crash 0.658 vs 0.658; auc_death 0.837 vs 0.835; rank change 0.52 vs 0.50. M2 beats M3 on crash in 5 of 9 years and on death in 4 of 9. The largest single-year gap is 0.015 (crash) and 0.036 (death). **M2's simplicity costs nothing material.** M2 is a plain weighted average of four parts, so the why-sentence traces directly to each part's weighted share; M3's weights are those same four parts, so it adds nothing a person can read.
Caveat: M2's weights were set by the owner after looking at M3's learned weights (which are fitted only on pre-test data) and at single-part results over 2018-2026. Its numbers are therefore not a clean out-of-sample test of those weights. The close match with M3 is the useful evidence: M3's own weights are learned strictly before each test year and land in the same place (mean Liquidity .46, Volatility .39, Drawdown .08, Tail risk .065).
## Recommended method
Ship M2 as the readable version of M3. Evidence order: M3 is the clean out-of-sample result (weights learned before each test year); M2 only restates M3's weights as round numbers chosen by the owner after seeing results, so it is supported by its tie with M3, not by its own AUCs. Plan rule: among winners prefer the one whose why-sentence traces to contributions; if two win, the simpler unless the other wins clearly. All five methods win; M2 ties M3 and is ahead of M1, M4 and M5 on crash; M4 and M5 win on death AUC (+0.05 and +0.06) but lose on crash, are less explainable and (M4) about six times less stable. No method wins clearly over M2/M3 on both outcomes, so the simplest strong method is chosen. Forward test: the four-week shadow run in plan 2.

## Final parts and weights
- Liquidity 45
- Volatility 35
- Drawdown 10 (30-day and 180-day blended, long_share 0.8)
- Tail risk 10
- Core rule unchanged: (Durability or Drawdown) and Liquidity and (Volatility or Tail risk). Parts with weight 0 stay in the presence check, so confidence and gating are evaluated correctly.
- Daily rank among graded coins, rescaled 0 to 100 (grade() re-ranks).

## Parts that never helped (remove or park)
Single-part results, mean 2018-2026:
```
                      auc_crash  auc_death  n_coins
method                                             
Volatility                0.705      0.632  996.778
Tail risk                 0.677      0.653  861.111
Drawdown                  0.590      0.533  996.778
Liquidity                 0.525      0.911  996.778
News tone                 0.516        NaN   22.000
Momentum                  0.486      0.494  985.444
Durability                0.485      0.531  985.444
Risk-adjusted return      0.472      0.472  985.444
On-chain health           0.463        NaN    1.222
```
- **Durability, Momentum, Risk-adjusted return**: crash AUC 0.47-0.49 (chance or worse), death AUC 0.47-0.53, and M3 gave them weight 0 in all nine years. Remove from the score. These three are exactly the inputs of today's M0, which explains why M0 is at chance.
- **On-chain health, News tone**: too sparse to test (on average 1 and 22 coins graded; 0% presence before 2024). Not shown to be useless, just unmeasurable. Park them until coverage exists; do not weight them.
- Drawdown alone is weak (crash 0.59, death 0.53) but earns 10 points in M2 and about 8% in M3; Liquidity alone is chance on crash (0.525) but very strong on death (0.911).

## Why the $10,000 volume floor and why long_share 0.8
- **$10,000**: a coin whose median daily dollar volume stays under $10,000 for 30 consecutive days while still tracked cannot be bought or sold in any useful size, so it is counted as dead (the plan's definition, recorded as required). The floor was fixed before any result and is not tuned.

- **long_share 0.8**: chosen by the rule, the best mean M1 auc_crash on fit years 2014-2017 only: 0.5 gives 0.643593, 0.67 gives 0.643739, 0.8 gives 0.643762. This is a near tie (difference 0.00002), so the ratio barely matters; 0.8 is kept because the rule picked it, not because it is shown to be better. No 2018+ result was used.

## Data-quality findings
- **giggle-fund (GIGGLE)** is wrongly excluded by the "-fund" substring rule: it is a real coin (median volume $20.5M, last close about $20.86). Fix by matching exact fund patterns. Its few rows are excluded from every method, so it only matters for coverage.
- **Likely wash or bad volume**: agentlisa (23-29 days of data, median volume $2.1B), creditlink ($1.8B, 23 days), concrete ($951M, 59 days) rank 3rd, 4th and 7th by volume among graded coins. Liquidity is the heaviest part of M2, so such coins can be over-graded; they have under 180 days of rows, so they carry few labels.
- **On-chain and news are too sparse to help**: presence is 0% through 2023, at most 4.3% in 2026.
- **M5 weakens in 2025-2026**: crash AUC 0.484 and 0.527 and negative Spearman; its missing-flag features carry 18% (2025) and 32% (2026) of its coefficient mass versus 5-13% earlier, a likely short-history proxy.
- **M0 ranks slightly inversely**: top-decile crash 49.6% against 45.7% in the bottom decile (mean over years).
- **2018 is thin**: 219 graded coins, below the plan's 300 guard (the data has only 229 slugs that year). The owner kept it. The verdict is the same with or without it (2019-2026 sensitivity above).
- Loader: 7,931 duplicate 2025 OHLCV rows dropped; zero slugs are "NA"/"null"/NaN.

## Coverage
Graded coins per year:
2013 8 | 2014 23 | 2015 29 | 2016 44 | 2017 118 | 2018 **219** | 2019 323 | 2020 530 | 2021 883 | 2022 1103 | 2023 1138 | 2024 1168 | 2025 2411 | 2026 1196
(rows: 1567, 6371, 9281, 12844, 25840, 63375, 98135, 145282, 254682, 369776, 408379, 423029, 429896, 280144)

Share of each part present (graded rows). Drawdown, Volatility and Liquidity are 1.000 in every year (they are what the core rule needs).
| year | Durability = Momentum = Risk-adj | Tail risk | On-chain | News |
|---|---|---|---|---|
| 2013 | .018 | .488 | 0 | 0 |
| 2014 | .943 | .776 | 0 | 0 |
| 2015 | .961 | .942 | 0 | 0 |
| 2016 | .972 | .884 | 0 | 0 |
| 2017 | .986 | .757 | 0 | 0 |
| 2018 | .993 | .834 | 0 | 0 |
| 2019 | .996 | .892 | 0 | 0 |
| 2020 | .996 | .875 | 0 | 0 |
| 2021 | .994 | .868 | 0 | 0 |
| 2022 | .998 | .931 | 0 | 0 |
| 2023 | .998 | .985 | 0 | 0 |
| 2024 | .999 | .991 | 0 | .026 |
| 2025 | .978 | .771 | 0 | .027 |
| 2026 | .669 | .898 | .006 | .043 |

Important: On-chain and News are essentially empty (0 in every year through 2023; at most 4.3% in 2026). They cannot help any method in 2018-2026. Durability, Momentum and Risk-adjusted return fall to .669 in 2026 because the PIT DMV table is thinner there (222,584 rows vs 332,568 ohlcv).

Label shares among graded rows with a known label:
| year | crash | death_180 | left_list_180 |
|---|---|---|---|
| 2013 | .662 | .906 | 0 |
| 2014 | .802 | .549 | 0 |
| 2015 | .420 | .643 | 0 |
| 2016 | .329 | .495 | 0 |
| 2017 | .612 | .089 | .003 |
| 2018 | .775 | .118 | .001 |
| 2019 | .457 | .194 | .001 |
| 2020 | .397 | .126 | 0 |
| 2021 | .618 | .081 | 0 |
| 2022 | .461 | .110 | 0 |
| 2023 | .217 | .127 | .001 |
| 2024 | .441 | .173 | .004 |
| 2025 | .402 | .155 | .244 |
| 2026 | .258 | .076 | .089 |

Note: 2013-2016 death shares (50-90%) come from tiny samples (8-44 coins) and the volume floor on thin early volume; they are fit-year only. 2025 left_list is .244 (many coins stop reporting in the last 180 days, not death).


## Per-year metrics, all six methods
```
M0
 year  auc_crash  auc_death  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman_grade_vs_fwd_dd  median_daily_rank_change  n_coins  n_days
 2018      0.453      0.490              0.782           0.824              0.111           0.136                    -0.075                     7.488      217     365
 2019      0.492      0.471              0.468           0.490              0.173           0.198                    -0.034                     6.076      322     365
 2020      0.450      0.479              0.387           0.474              0.105           0.122                    -0.052                     5.930      528     366
 2021      0.480      0.497              0.632           0.642              0.080           0.068                    -0.019                     5.887      882     365
 2022      0.505      0.433              0.499           0.521              0.082           0.159                     0.023                     6.219     1100     365
 2023      0.474      0.493              0.229           0.271              0.120           0.127                    -0.021                     6.016     1137     365
 2024      0.491      0.463              0.447           0.455              0.150           0.215                     0.019                     6.250     1167     366
 2025      0.489      0.482              0.440           0.444              0.141           0.154                     0.007                     6.229     2399     360
 2026      0.431      0.505              0.233           0.346              0.085           0.075                    -0.049                     5.855     1117     222

M1
 year  auc_crash  auc_death  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman_grade_vs_fwd_dd  median_daily_rank_change  n_coins  n_days
 2018      0.557      0.712              0.816           0.727              0.276           0.027                     0.136                     4.286      219     365
 2019      0.623      0.738              0.631           0.331              0.537           0.040                     0.252                     3.537      323     365
 2020      0.599      0.714              0.567           0.297              0.342           0.022                     0.255                     3.342      530     366
 2021      0.604      0.680              0.755           0.499              0.216           0.020                     0.237                     3.397      883     365
 2022      0.636      0.644              0.637           0.363              0.243           0.054                     0.272                     3.561     1103     365
 2023      0.626      0.670              0.373           0.107              0.311           0.054                     0.274                     3.361     1138     365
 2024      0.631      0.630              0.616           0.272              0.363           0.124                     0.289                     3.451     1168     366
 2025      0.588      0.618              0.531           0.296              0.318           0.103                     0.193                     3.688     2411     360
 2026      0.559      0.559              0.378           0.170              0.157           0.085                     0.193                     2.232     1196     243

M2
 year  auc_crash  auc_death  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman_grade_vs_fwd_dd  median_daily_rank_change  n_coins  n_days
 2018      0.596      0.889              0.849           0.661              0.527           0.000                     0.266                     0.662      219     365
 2019      0.666      0.913              0.689           0.223              0.835           0.000                     0.344                     0.506      323     365
 2020      0.690      0.887              0.674           0.246              0.640           0.000                     0.403                     0.572      530     366
 2021      0.656      0.829              0.782           0.414              0.390           0.003                     0.349                     0.610      883     365
 2022      0.666      0.866              0.662           0.301              0.555           0.005                     0.321                     0.426     1103     365
 2023      0.711      0.842              0.424           0.065              0.567           0.020                     0.386                     0.449     1138     365
 2024      0.671      0.817              0.622           0.227              0.679           0.026                     0.335                     0.441     1168     366
 2025      0.605      0.755              0.519           0.246              0.411           0.016                     0.198                     0.495     2411     360
 2026      0.658      0.731              0.403           0.100              0.261           0.021                     0.274                     0.535     1196     243

M3
 year  auc_crash  auc_death  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman_grade_vs_fwd_dd  median_daily_rank_change  n_coins  n_days
 2018      0.582      0.922              0.848           0.660              0.559           0.000                     0.230                     0.641      219     365
 2019      0.663      0.915              0.685           0.222              0.838           0.000                     0.340                     0.448      323     365
 2020      0.686      0.899              0.670           0.251              0.656           0.000                     0.392                     0.512      530     366
 2021      0.650      0.838              0.781           0.424              0.397           0.002                     0.340                     0.494      883     365
 2022      0.663      0.870              0.658           0.303              0.558           0.005                     0.315                     0.368     1103     365
 2023      0.721      0.808              0.442           0.059              0.538           0.021                     0.416                     0.445     1138     365
 2024      0.687      0.781              0.643           0.205              0.633           0.029                     0.373                     0.602     1168     366
 2025      0.612      0.749              0.525           0.242              0.407           0.018                     0.213                     0.483     2411     360
 2026      0.663      0.730              0.403           0.100              0.260           0.019                     0.279                     0.507     1196     243

M4
 year  auc_crash  auc_death  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman_grade_vs_fwd_dd  median_daily_rank_change  n_coins  n_days
 2018      0.566      0.929              0.844           0.673              0.519           0.000                     0.204                     1.774      219     365
 2019      0.657      0.906              0.662           0.241              0.824           0.000                     0.321                     3.280      323     365
 2020      0.680      0.897              0.663           0.247              0.639           0.002                     0.370                     5.014      530     366
 2021      0.633      0.897              0.712           0.408              0.517           0.006                     0.313                     4.101      883     365
 2022      0.658      0.936              0.581           0.282              0.778           0.012                     0.307                     3.764     1103     365
 2023      0.712      0.888              0.411           0.063              0.726           0.042                     0.377                     4.007     1138     365
 2024      0.666      0.861              0.467           0.160              0.879           0.069                     0.319                     3.678     1168     366
 2025      0.630      0.813              0.419           0.167              0.549           0.021                     0.235                     2.974     2411     360
 2026      0.680      0.866              0.336           0.072              0.494           0.025                     0.268                     1.693     1196     243

M5
 year  auc_crash  auc_death  crash_rate_bottom  crash_rate_top  death_rate_bottom  death_rate_top  spearman_grade_vs_fwd_dd  median_daily_rank_change  n_coins  n_days
 2018      0.572      0.926              0.837           0.664              0.561           0.000                     0.224                     1.010      219     365
 2019      0.643      0.930              0.671           0.237              0.835           0.003                     0.298                     0.722      323     365
 2020      0.659      0.924              0.660           0.277              0.686           0.000                     0.330                     0.765      530     366
 2021      0.586      0.890              0.739           0.475              0.475           0.003                     0.231                     0.629      883     365
 2022      0.607      0.926              0.624           0.348              0.632           0.001                     0.195                     0.537     1103     365
 2023      0.671      0.907              0.406           0.095              0.659           0.011                     0.272                     0.541     1138     365
 2024      0.602      0.908              0.557           0.311              0.796           0.012                     0.173                     0.524     1168     366
 2025      0.484      0.789              0.418           0.420              0.476           0.023                    -0.065                     0.613     2411     360
 2026      0.527      0.835              0.302           0.226              0.421           0.029                    -0.055                     0.570     1196     243

```
## What was not tested
- Any other weights for M2 (the owner's set was run once; no search). Weights were not tested on a period the owner had not seen.
- Transaction costs, holding a portfolio by grade, or any trading return. Only crash (-50% within 90 days) and death within 180 days were scored.
- Other label definitions or thresholds (the -50% crash line, the 0.2 x peak silence rule, the $10,000 floor).
- On-chain and news value once their coverage grows.
- Survivorship in the source: coins that never entered the table cannot appear; delisted coins appear only as far as the table tracked them.
- Uncertainty: no confidence intervals or significance tests; per-day AUCs are strongly autocorrelated, so the 9-year win counts are the main evidence, and 2013-2017 had under 120 coins a year.
- Different universes (market-cap tiers) and the 2018-2026 effect of the wrapped/RWA exclusion list.
- Re-fitting M3/M4/M5 with tuned settings (all used defaults, one seed).
