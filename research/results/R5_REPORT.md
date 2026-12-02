# Research round 5: full results (development period 2020-01-01 → 2025-11-30)

Pre-registration: `research/PREREGISTRATION_R5.md` (commits c4ba97d and 0611ee6; the latter is a feasibility-note clarification made before any data was read). Harness: `research/round5.py` (commit 5bc2d0f, before any round-5 data was read).
Variant LS1 (liquidity-shock fade: H1 range at least 2 × prior ATR14, close in the extreme quarter, fade with a structural target of 1.0–1.2R), one hypothesis, α = 0.05.
Data: Dukascopy M15 bid (`history-long`), 22 tradeable pairs, round-trip spreads as pre-registered.

## Result: development gate failed, holdout sealed

| Measure | LS1 | Gate | Outcome |
|---|---|---|---|
| Trades | 13,648 | ≥ 200 | pass |
| Decided win rate | 39.6 % | ≥ 60 % | fail |
| Profit factor | 0.51 | ≥ 1.35 | fail |
| Bootstrap p (expectancy ≤ 0) | 1.000 | < 0.05 | fail |

LS1 is **FAIL**. Per §5 of the pre-registration, the sealed holdout (2025-12-01 → now) was not opened, and `research/results/R5_HOLDOUT_OPENED.json` was not created.

Pooled expectancy is −0.36R. G10 pairs average −0.31R and crosses −0.42R. No tradeable pair has positive expectancy (0 of 22).

Every development year is negative: 2020 −0.41R, 2021 −0.44R, 2022 −0.27R, 2023 −0.35R, 2024 −0.39R, 2025 −0.34R.

## Trade anatomy (post-hoc, descriptive)

- 39.6 % of trades hit the target. The mean structural target is 1.20R.
- Median stop is 10.3 pips. Winners average +0.97R after spread, and losers average −1.24R.
- Spread therefore costs about 0.23R per trade. The feasibility note in §3 assumed 0.10–0.20R, so the note was optimistic for this rule's stop sizes. The note was context, not a rule, and no gate was changed.
- Before costs, expectancy is about −0.13R by arithmetic (39.6 % × 1.20R − 60.4 %).
- The long/short split is even (6,779 buys, 6,869 sells), so the result is not a one-sided artefact.

## Per pair (development, LS1, all 22 tradeable pairs)

| Pair | Trades | Decided WR | PF | Expectancy (R) |
|---|---|---|---|---|
| EUR/USD (G10) | 768 | 40.2% | 0.59 | -0.284 |
| GBP/USD (G10) | 910 | 42.0% | 0.65 | -0.233 |
| USD/JPY (G10) | 609 | 34.2% | 0.49 | -0.382 |
| USD/CAD (G10) | 759 | 39.4% | 0.55 | -0.327 |
| AUD/USD (G10) | 457 | 41.4% | 0.60 | -0.275 |
| USD/CHF (G10) | 711 | 42.2% | 0.59 | -0.286 |
| NZD/USD (G10) | 444 | 40.5% | 0.55 | -0.328 |
| EUR/GBP (G10) | 473 | 41.9% | 0.54 | -0.336 |
| EUR/JPY (G10) | 684 | 37.7% | 0.52 | -0.355 |
| GBP/JPY (G10) | 754 | 40.1% | 0.59 | -0.290 |
| AUD/JPY | 457 | 39.2% | 0.53 | -0.348 |
| CAD/JPY | 616 | 34.6% | 0.40 | -0.500 |
| CHF/JPY | 686 | 36.7% | 0.43 | -0.456 |
| NZD/JPY | 425 | 33.9% | 0.37 | -0.535 |
| EUR/AUD | 558 | 41.4% | 0.57 | -0.308 |
| EUR/CAD | 884 | 39.9% | 0.48 | -0.397 |
| EUR/CHF | 478 | 42.9% | 0.54 | -0.334 |
| GBP/AUD | 556 | 41.5% | 0.56 | -0.320 |
| GBP/CAD | 937 | 39.6% | 0.43 | -0.454 |
| GBP/CHF | 835 | 38.0% | 0.37 | -0.531 |
| AUD/NZD | 188 | 47.3% | 0.55 | -0.323 |
| AUD/CAD | 459 | 42.5% | 0.52 | -0.360 |

## Notes (post-hoc: descriptive, not tested results; they cannot be used to promote anything from this round)

- The result is negative before costs too, so the failure is not only a cost problem. The cost problem is still real: small stops make spread expensive.
- Reversing the rule is the obvious next question. It would be a new hypothesis chosen after seeing these results, so it needs its own pre-registration. The 2020–2025 window has now been searched in every round, so it cannot give a clean test of a new idea. The holdout (2025-12-01 → now) is still the only untouched data, and it stays sealed.
