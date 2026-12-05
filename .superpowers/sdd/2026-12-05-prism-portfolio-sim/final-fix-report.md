# Final fix report

- Important 1: Comparison tab now says a bad close is replaced by the last good close (a 0% day; the filter never changes a pick or a weight).
- Important 2: lead() is data-driven. It uses c2_rank (Sharpe percentile, whole-period max_dd and vol percentile). The Sharpe wording (about the same as / better than / worse than) depends on P1's percentile (40-60% = about the same). The old inverted branch is removed. Reason 2 now gives 55.5% for Sharpe, 99.5% for drawdown and 100.0% for vol.
- Minors: comparison.md notes 2018 (1.9 points) and that the 6 passes include partial 2026. The page reads held days from the schedule. The Run 1 tab shows the no-grade note, with dates borrowed from run 1b and labelled as such.
- Page regenerated. Run 2 and comparison shots retaken (1280 and 375, light and dark) in ~/cryptoprism-portfolio-sim/shots/ and looked at. Run 1 and 1b shots were not retaken.
- Tests: 207 passed.

New lead: "Does the Prism Score make sense? Yes, as a safety grade, but only just. It cuts drawdowns and swings, but its risk-adjusted return (Sharpe) is about the same as random picks."
