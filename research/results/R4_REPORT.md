# Research round 4: full results (development period 2020-01-01 → 2025-11-30)

Pre-registration: `research/PREREGISTRATION_R4.md`, committed as c85be98 before any round-4 data was read.
Variant RN1 (round-number rejection, structural R:R 1.0–1.2), one hypothesis, α = 0.05.
Data: Dukascopy M15 bid (`history-long`, 2019-01-01 → 2026-12-02 10:15 UTC), 22 tradeable pairs, round-trip spreads as pre-registered.

## Result: development gate failed, holdout sealed

| Measure | RN1 | Gate | Outcome |
|---|---|---|---|
| Trades | 21,289 | ≥ 200 | pass |
| Decided win rate | 40.8 % | ≥ 60 % | fail |
| Profit factor | 0.61 | ≥ 1.35 | fail |
| Bootstrap p (expectancy ≤ 0) | 1.000 | < 0.05 | fail |

RN1 is **FAIL**. Per §5 of the pre-registration, the sealed holdout (2025-12-01 → now) was not opened, and `research/results/R4_HOLDOUT_OPENED.json` was not created.

Trade anatomy: 40.7 % of trades hit the target, with a mean structural target of 1.19R and a median stop of 16.4 pips. After spread, the average winner returns +1.03R and the average loser −1.16R, so the spread costs about 0.16R per trade.

Every development year is negative: 2020 −0.25R, 2021 −0.33R, 2022 −0.22R, 2023 −0.25R, 2024 −0.30R, 2025 −0.28R. G10 pairs average −0.22R and crosses −0.31R. Pooled expectancy is −0.27R.

## Per pair (development, RN1, all 22 tradeable pairs)

| Pair | Trades | Decided WR | PF | Expectancy (R) |
|---|---|---|---|---|
| EUR/USD (G10) | 913 | 39.9% | 0.63 | -0.247 |
| GBP/USD (G10) | 1103 | 43.4% | 0.76 | -0.152 |
| USD/JPY (G10) | 1022 | 43.0% | 0.76 | -0.149 |
| USD/CAD (G10) | 899 | 42.7% | 0.69 | -0.199 |
| AUD/USD (G10) | 781 | 39.8% | 0.61 | -0.264 |
| USD/CHF (G10) | 814 | 38.7% | 0.56 | -0.308 |
| NZD/USD (G10) | 754 | 42.2% | 0.64 | -0.244 |
| EUR/GBP (G10) | 599 | 38.9% | 0.53 | -0.338 |
| EUR/JPY (G10) | 1168 | 43.8% | 0.74 | -0.166 |
| GBP/JPY (G10) | 1324 | 41.2% | 0.68 | -0.211 |
| AUD/JPY | 1040 | 40.1% | 0.60 | -0.275 |
| CAD/JPY | 991 | 36.1% | 0.48 | -0.392 |
| CHF/JPY | 1162 | 41.0% | 0.60 | -0.275 |
| NZD/JPY | 934 | 39.0% | 0.52 | -0.351 |
| EUR/AUD | 1242 | 43.6% | 0.70 | -0.193 |
| EUR/CAD | 1053 | 42.2% | 0.62 | -0.260 |
| EUR/CHF | 634 | 40.8% | 0.56 | -0.317 |
| GBP/AUD | 1303 | 44.5% | 0.71 | -0.184 |
| GBP/CAD | 1184 | 37.2% | 0.49 | -0.385 |
| GBP/CHF | 1005 | 36.4% | 0.44 | -0.440 |
| AUD/NZD | 591 | 37.6% | 0.42 | -0.465 |
| AUD/CAD | 773 | 41.7% | 0.56 | -0.317 |

## Notes (post-hoc: these are interpretation, not tested results, and cannot be used to promote anything from this round)

- Before costs, the average trade is about −0.11R by arithmetic (40.7 % × 1.19R − 59.3 %). The sign is wrong for the hypothesis. This is not only a cost problem.
- A symmetric random walk with these reward-to-risk ratios would hit its target about 46 % of the time before costs. RN1 hit 40.7 %, so price tended to continue through round levels rather than reverse at them.
- The break-even decided win rate at a 1.19R average target and about 0.16R spread cost is roughly 53 %. The 60 % gate asks for a clearly larger edge.
- A reversed version of the rule is the obvious next question. It would be a hypothesis chosen after seeing these results, so it needs its own pre-registration. The 2020–2025 development window has now been searched in every round so far, so it cannot serve as a clean test of a new idea. The holdout (2025-12-01 → now) is the only untouched data left, and it is kept sealed.
