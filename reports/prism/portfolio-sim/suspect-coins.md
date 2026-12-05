# Suspect calm coins: KiiChain, ADI, CoinDepo, WFI

Checked on 5 Dec 2026 from local data only (`data/prism/ohlcv_*.parquet`, to 1 Dec 2026). The rule: exclude a coin only with evidence of a peg, a deposit or yield token, or a stale price. None of the four has that evidence, so **all four stay graded**.

Run 1 weight in P1 (share of weight-days): KiiChain 0.07%, ADI 0.05%, CoinDepo 0.21%, WFI 0.00%. Together 0.3%. They could not move the verdict.

## Numbers

"Daily std" is the standard deviation of daily log returns. The repo's peg test needs 90% of 90 days within 3% of $1, or a daily std below 0.6% away from $1. The stale test needs a 30-row std below 0.05%.

| Coin | Rows | First / last | Yearly vol | Price path | Calm stretch (daily std) | Median volume / day | Up-day share, calm months |
|---|---|---|---|---|---|---|---|
| KiiChain (KII) | 109 | 14 Aug – 1 Dec 2026 | 320% (all), ~21% since Oct | 0.020 – 0.091; since Oct 0.080 – 0.091, drifting down | Oct–Nov: 1.1% | $14.8M (Oct–Nov $6–8M) | 52%, 40% |
| ADI (ADI) | 193 | 19 Dec 2025 – 1 Dec 2026 | 113% (2026) | 1.21 → 8.74 (7x), no rows May–Aug, then 8.2 → 7.05 | Oct–Nov: 0.9–1.0% | $1.8M | 25–32% |
| CoinDepo (COINDEPO) | 266 | 10 Mar – 1 Dec 2026 | 27% | 0.068 → 0.125, mostly upward | May–Jun: 0.15–0.35% | $1.6M | 87%, 74% (May, Jun); 40–58% after |
| WFI (WFI) | 515 | 20 Jun 2025 – 1 Dec 2026 | 71% (2025), 36% (2026) | 0.39 → 2.97, then 1.98 – 2.29 since Apr 2026 | May–Nov 2026: 0.5–2.3% | $2.0M | 40–58% |

Share of days within 1% of a round price: KiiChain 0%, ADI 18% (2026, near whole dollars), CoinDepo 2%, WFI 24% (2025) and 11% (2026). Since Apr 2026, WFI closed within 1% of $2.00 on 15% of days and within 3% of $2.03 on 81%.

## Findings

- **KiiChain: keep.** A new listing with a wild first month (two moves of more than 100% in a day in August), then a quiet but moving price: daily std 1.1%, about 20 times the stale floor. Volume is real ($6–8M a day). No fixed level and no peg. It looks calm only because the history is short.
- **ADI: keep.** It rose 7x in 2026 and fell 19% from its September high. That is a traded coin. The four-month gap in rows is a data gap, not a stale price, and the calm October–November std (0.9%) is far above the stale floor.
- **CoinDepo: keep, with a note.** It is the token of a crypto lending platform, not a deposit receipt by name. In May and June 2026 it rose almost every day (87% and 74% up-days, daily std 0.15–0.35%), which is how a yield-accruing or managed price looks. But from July it moved like a coin again (40–58% up-days, std 0.9–1.7%, a 33% jump in July). Two smooth months are not enough evidence for a yield token. Watch it.
- **WFI: keep, with a note.** It traded in a narrow band around $2.00–2.10 for eight months (81% of days within 3% of $2.03), with a floor near $1.98. That looks managed, but it is not a fiat peg, the band has no fixed centre, and the std (0.5–2.3%) is above both the peg and stale tests. P1 never held it in run 1.

## What would change this

- A project page saying CoinDepo's price accrues yield, or that WFI is bought back at a fixed price, would be evidence. This check used local data only (no network).
- A future rule could catch "a slug whose 90-day up-day share is above 85% with daily std below 0.5%". It is not added here because it would fire on CoinDepo for only two months and has no other known target.
