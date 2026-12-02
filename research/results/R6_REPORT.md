# Research round 6: full results (development period 2020-01-01 → 2025-11-30)

Pre-registration: `research/PREREGISTRATION_R6.md` (commit 85f0ff4; clarification 913495c, made before any round-6 data was read). Harness: `research/round6.py` (commit e5971af, before any round-6 data was read).
Variant PDR1 (prior-day break and retest, continuation entry, structural R:R 1.3–2.0, 15-pip minimum stop), one hypothesis, α = 0.05.
Gates for this round follow the owner's 55 % decided win-rate target. The PF gate is 1.35.
Data: Dukascopy M15 bid (`history-long`), 22 tradeable pairs, round-trip spreads as pre-registered.

## Result: development gate failed, holdout sealed

| Measure | PDR1 | Gate | Outcome |
|---|---|---|---|
| Trades | 2,371 | ≥ 200 | pass |
| Decided win rate | 30.9 % | ≥ 55 % | fail |
| Profit factor | 0.66 | ≥ 1.35 | fail |
| Bootstrap p (expectancy ≤ 0) | 1.000 | < 0.05 | fail |

PDR1 is **FAIL**. Per §5 of the pre-registration, the sealed holdout (2025-12-01 → now) was not opened, and `research/results/R6_HOLDOUT_OPENED.json` was not created.

Pooled expectancy is −0.21R. G10 pairs average −0.16R and crosses −0.25R. One of 22 tradeable pairs has positive expectancy.

Development years: 2020 −0.05R, 2021 −0.34R, 2022 −0.19R, 2023 −0.31R, 2024 −0.22R, 2025 −0.21R. 2020 is the only near-breakeven year.

## Trade anatomy (post-hoc, descriptive)

- Exits: 565 targets hit (23.8 %), 1,307 stops hit (55.1 %), 469 breakeven exits (19.8 %), 30 expired.
- Decided win rate is 565 ÷ (565 + 1,307) = 30.9 %. Breakeven exits are excluded from it, per the pre-registration.
- Mean structural target is 1.88R, and the median stop is 22.4 pips.
- Average spread cost is about 0.11R per trade. Before costs, expectancy is about −0.10R by arithmetic.
- The breakeven rule applies because targets of 1.5R and above are in range. It moves the stop to entry + 0.5 pip once price reaches +1R. About 89 % of trades carry it (structural R:R of 1.5 or more), and about one trade in five exits there. That rule is shared with earlier rounds and was not changed here.
- Long/short split: 1,274 buys and 1,097 sells.

## Per pair (development, PDR1, all 22 tradeable pairs)

| Pair | Trades | Decided WR | PF | Expectancy (R) |
|---|---|---|---|---|
| EUR/USD (G10) | 84 | 29.2% | 0.64 | -0.235 |
| GBP/USD (G10) | 163 | 30.6% | 0.67 | -0.202 |
| USD/JPY (G10) | 94 | 51.5% | 1.67 | +0.257 |
| USD/CAD (G10) | 112 | 21.8% | 0.39 | -0.402 |
| AUD/USD (G10) | 50 | 20.9% | 0.41 | -0.435 |
| USD/CHF (G10) | 83 | 32.3% | 0.77 | -0.133 |
| NZD/USD (G10) | 64 | 26.9% | 0.58 | -0.278 |
| EUR/GBP (G10) | 63 | 37.5% | 0.91 | -0.050 |
| EUR/JPY (G10) | 143 | 35.8% | 0.89 | -0.064 |
| GBP/JPY (G10) | 175 | 31.2% | 0.71 | -0.183 |
| AUD/JPY | 102 | 30.4% | 0.70 | -0.185 |
| CAD/JPY | 119 | 34.4% | 0.80 | -0.121 |
| CHF/JPY | 131 | 23.3% | 0.42 | -0.366 |
| NZD/JPY | 91 | 38.2% | 0.89 | -0.064 |
| EUR/AUD | 117 | 33.7% | 0.74 | -0.162 |
| EUR/CAD | 142 | 38.8% | 0.91 | -0.056 |
| EUR/CHF | 43 | 23.7% | 0.34 | -0.486 |
| GBP/AUD | 179 | 29.2% | 0.56 | -0.295 |
| GBP/CAD | 184 | 20.5% | 0.36 | -0.474 |
| GBP/CHF | 149 | 34.4% | 0.73 | -0.177 |
| AUD/NZD | 35 | 24.1% | 0.43 | -0.409 |
| AUD/CAD | 48 | 18.4% | 0.33 | -0.505 |

## Notes (post-hoc: descriptive, not tested results; they cannot be used to promote anything from this round)

- The result is negative before costs too, so the failure is not only a cost problem.
- The win rate is far from the 55 % gate. At the observed 1.88R average target and 0.11R cost, PF 1.35 needs about 46 % wins, well above the 31 % achieved.
- Only 1.5 trades per day were taken across 22 pairs. Trade count is not the constraint.
- A reversed version, or a different break level, would be a new hypothesis chosen after these results. It needs its own pre-registration. The 2020–2025 window has now been searched in every round, so it cannot give a clean test of a new idea. The holdout (2025-12-01 → now) is still the only untouched data, and it stays sealed.
