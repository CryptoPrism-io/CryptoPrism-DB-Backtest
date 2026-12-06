# Trading signals research: robustness checks

Data sealed at 2025-11-30. Each check changes one setting. The walk-forward long-only book is re-picked each year under that setting, and the frozen config (A-B-k3-f50-L) is re-run under it. Random controls (200 seeds) are rebuilt under the same setting. Bitcoin is the same in every row. Test 1 needs the book to beat the random median in all but 2 of the years tested.

| check | book | config | Sharpe 2018–25 | max DD | test 1 (beat random) | test 2 (Sharpe > BTC) | test 3 (DD < BTC) | bar |
|---|---|---|---|---|---|---|---|---|
| as tested | walk-forward | A-B-k3-f50-L, B-B-k3-fnone-L | 0.99 | -31.1% | FAIL 4/8 | pass | pass | no |
| as tested | frozen | A-B-k3-f50-L | 1.24 | -31.1% | FAIL 3/8 | pass | pass | no |
| trail k = 2 | walk-forward | A-ALL-k2-f50-L, A-B-k2-f50-L, A-B-k2-fnone-L, B-B-k2-fnone-L | 0.48 | -45.3% | FAIL 3/8 | FAIL | pass | no |
| trail k = 2 | frozen | A-B-k2-f50-L | 0.99 | -44.0% | FAIL 3/8 | pass | pass | no |
| trail k = 4 | walk-forward | A-B-k4-f50-L, A-B-k4-fnone-L, B-B-k4-fnone-L | 0.89 | -27.1% | FAIL 4/8 | pass | pass | no |
| trail k = 4 | frozen | A-B-k4-f50-L | 1.10 | -25.9% | FAIL 5/8 | pass | pass | no |
| grade floor off | walk-forward | B-B-k3-fnone-L | 0.92 | -33.3% | FAIL 5/8 | pass | pass | no |
| grade floor off | frozen | A-B-k3-fnone-L | 0.91 | -31.8% | FAIL 5/8 | pass | pass | no |
| grade floor 50 on | walk-forward | A-ALL-k2-f50-L, A-B-k3-f50-L, B-B-k3-f50-L | 0.94 | -45.3% | FAIL 3/8 | pass | pass | no |
| grade floor 50 on | frozen | A-B-k3-f50-L | 1.24 | -31.1% | FAIL 3/8 | pass | pass | no |
| costs doubled (0.4% per side) | walk-forward | A-B-k3-f50-L, B-B-k3-fnone-L | 0.93 | -32.1% | FAIL 4/8 | pass | pass | no |
| costs doubled (0.4% per side) | frozen | A-B-k3-f50-L | 1.18 | -32.1% | FAIL 3/8 | pass | pass | no |
| book size 5 slots | walk-forward | A-B-k3-fnone-L, B-B-k3-f50-L | 0.87 | -26.5% | pass 6/8 | pass | pass | yes |
| book size 5 slots | frozen | A-B-k3-f50-L | 0.99 | -20.3% | FAIL 4/8 | pass | pass | no |
| book size 15 slots | walk-forward | A-B-k3-fnone-L, B-B-k3-fnone-L | 1.16 | -37.1% | FAIL 4/8 | pass | pass | no |
| book size 15 slots | frozen | A-B-k3-f50-L | 1.24 | -33.7% | FAIL 3/8 | pass | pass | no |
| without the best year | walk-forward | A-B-k3-f50-L, B-B-k3-fnone-L | 0.77 | -31.6% | FAIL 3/7 | pass | pass | no |
| without the best year | frozen | A-B-k3-f50-L | 0.96 | -31.1% | FAIL 2/7 | pass | pass | no |
| universe top 50 | walk-forward | A-ALL-k2-f50-L, A-B-k3-fnone-L, B-B-k3-fnone-L, C-B-k2-fnone-L | 0.59 | -29.7% | FAIL 1/8 | FAIL | pass | no |
| universe top 50 | frozen | A-B-k3-f50-L | 0.56 | -26.0% | FAIL 3/8 | FAIL | pass | no |
| universe top 150 | walk-forward | A-B-k2-fnone-L, A-B-k3-fnone-L, B-B-k2-fnone-L, C-B-k3-f50-L | 0.60 | -42.0% | FAIL 4/8 | FAIL | pass | no |
| universe top 150 | frozen | A-B-k3-f50-L | 0.97 | -31.5% | FAIL 4/8 | pass | pass | no |
| breakout entries (frozen config) | frozen exits + regime | A-B-k3-f50-L | 1.24 | -31.1% | FAIL 3/8 | pass | pass | no |
| random entries, same count (median of 200) | frozen exits + regime | A-B-k3-f50-L | 0.86 | -19.3% | n/a (is the control) | pass | pass | no |
| fill every free slot, no signal (median of 50) | frozen exits + regime | A-B-k3-f50-L | 0.25 | -56.0% | FAIL 2/8 | FAIL | pass | no |

## What holds and what breaks

- Tests 2 and 3 (beat bitcoin on Sharpe and drawdown) hold in 18 of 22 rows. They break in: trail k = 2 (walk-forward); universe top 50 (walk-forward); universe top 50 (frozen); universe top 150 (walk-forward).
- Test 1 (beat the random median year by year) passes for the walk-forward book in 1 of 11 checks: book size 5 slots; for the frozen config in 0 of 11.
- Full bar passed in: book size 5 slots (walk-forward).
- One pass in 22 rows, on a setting that fails for the frozen config, is not a sign of a robust edge. Trying the bar many ways makes one pass likely by luck.

### Is the edge in the entries or in the exits and regime? (frozen config, in-sample)

- All three rows keep the frozen config's exits, stops, sizing and BTC regime; only the entry changes.
- Random entries (same day and count as the real trades, random coin) score Sharpe 0.86 with drawdown -19.3%. In this in-sample run that beats bitcoin (0.69, -81.5%).
- Filling every free slot with no signal trades 533 times a year instead of 58 and drops to Sharpe 0.25, drawdown -56.0%.
- Breakout entries score 1.24 and beat 98% of the 200 random books over the whole period, but only 3 of 8 single years.
- Reading, in-sample: the frozen config was picked as the best of 180 by Sharpe over 2014–2025, which includes every test year, so its breakout days are chosen in-sample and these rows are not out-of-sample evidence. Within it, filling every slot scores 0.25, below BTC; random coins on its breakout days score 0.86; its own coins add about 0.4 Sharpe more, not steadily from year to year. Part of the fill row's drop is cost: it trades about 9x more.
- Out of sample: the walk-forward random books copy the walk-forward picks' breakout days. Their whole-period median Sharpe is 0.73 (0.69 without the slot cap), about bitcoin's 0.69. So breakout timing alone is not shown to beat bitcoin on Sharpe. The walk-forward book scores 0.99 with drawdown -31.1% against bitcoin's -81.5%, but its coins beat the random median in only 4 of 8 years.

## Notes

- k = 4 is outside the 180-config grid. Its walk-forward pool is the 30 long-only configs with k = 4.
- k = 2, floor off and floor on re-pick from the long-only configs with that value only. For the frozen config, floor on is the config as tested.
- Book size scales the regime's slot count: 5 or 15 instead of 10 (regime B's high-volatility halving keeps its ratio).
- Without the best year: the year with the highest Sharpe for that book is removed from the book, the random books and bitcoin, and the tests run on the 7 years left (test 1 then needs 5).
- Universe top 50 and top 150 rebuild the daily universe by 30-day median dollar volume (same rule as top 100).
- Random entries: the frozen config's real run sets how many trades open each day; each random book opens that many random coins that pass the same gates, with the same sizing and exits. The row shows the seed with the median Sharpe.
- Fill every free slot: no entry signal. Each day every free slot opens a random coin that passes the same gates (universe, price-jump guard, grade floor 50), with the same sizing, stops, trail, regime and exits. 50 seeds; the row shows the median one. Its test 1 is against the same random median as the frozen config.
- Runtime: 1572 s with 6 workers.
