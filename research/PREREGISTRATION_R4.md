# Research round 4: pre-registration (written 2 Dec 2026, before any round-4 data was loaded)

This file fixes every hypothesis, rule, parameter, data split and pass criterion **before** the
`history-long` data is read for this round. Nothing below may be changed after results are seen.
Anything added later is labelled "post-hoc" and cannot be promoted to ACTIVE on the basis of this
round.

Shared mechanics are those of `research/PREREGISTRATION.md` §1–3 and §5, unchanged: the 22-pair
tradeable universe and round-trip spreads, the adverse half-spread entry, the 6-pip and 3 × ATR14
stop bounds, the unforced structural target (92 % of runway, rejected below the minimum R:R), the
M15 bid walk with stop-first ordering, one open position per pair, at most one new setup per pair
per UTC day, the portfolio exposure cap and 0.5R correlated sizing, the day-clustered bootstrap and
the 1,000-shuffle Monte Carlo.

## 0. Why this round exists

The round-3 record (`research/results/ROUND3_REPORT.md`) found no family with a positive expectancy
after costs. The 60 % decided win-rate target at R:R 1.0–1.2 has not been reached by any tested
family. This round tests one new mechanism. It does not assume the result.

## 1. Hypothesis (one in total, so α = 0.05)

**Round-number rejection.** Osler (2003, *Journal of Finance* 58(5): 1791–1819) reports that
take-profit orders cluster particularly strongly at round numbers, and Osler (2000, FRBNY *Economic
Policy Review*) reports that support and resistance levels help predict intraday trend
interruptions. Hypothesis: when an H1 bar opens on one side of a round level, trades to it, and
closes back on its opening side, trading the rejection back toward the bar's open has positive
expectancy after costs at a structural R:R of 1.0–1.2.

The hypothesis does not depend on the stop-order clustering that Osler also reports.

Because only one variant is tested, α = 0.05 / 1 = 0.05. The development window (2020-01 → 2025-11)
was already searched in rounds 1–3. For this round the development gate is therefore a screen, and
the sealed holdout is the decisive test.

## 2. Universe, data and split

- Universe: the 22 tradeable pairs of `research/PREREGISTRATION.md` §1. The six strength-only
  crosses are not traded. No pair is excluded for performance.
- Source: Dukascopy M15 bid candles from the `history-long` branch. H1 and H4 are resampled from M15
  (UTC, left-labelled), as in round 3.
- Warm-up: 2019-01-01 → 2019-12-31 (indicators only, no trades scored).
- **Development:** signals dated 2020-01-01 → 2025-11-30.
- **Sealed holdout:** signals dated 2025-12-01 → last available bar. Opened **once**, and only if
  the variant passes development. `research/round4.py --open-holdout` writes
  `research/results/R4_HOLDOUT_OPENED.json` and refuses to run a second time. The holdout is not
  simulated in development mode: setups dated on or after 2025-12-01 are dropped before simulation.

## 3. Rule RN1 (the only variant)

**Round levels.** Levels lie on a 50-pip grid: price = k × 50 × pip, for integer k, where pip is
`PAIRS[pair].pip`. For most pairs these are the x.xx00 and x.xx50 figures. For JPY pairs they are
the whole-yen and half-yen figures.

**Signal bar.** A closed H1 bar *i* (indexed by its open time) whose close time (open + 1 h) is
between 07:00 and 17:00 UTC inclusive. This matches `H1_ACTIVE_CLOSE_HOURS` in `engine/config.py`.
Bars with an undefined H1 ATR14 are skipped.

**Trigger, short (fade resistance).** Let L be the smallest grid level strictly above open_i.
Trigger if high_i ≥ L **and** close_i < L.

**Trigger, long (fade support).** Let L be the largest grid level strictly below open_i. Trigger if
low_i ≤ L **and** close_i > L.

Only the level nearest the open is considered for each bar. At most one setup per bar.

**Entry.** Market at close_i ± 0.5 × spread (adverse), as in §3 of the base preregistration.

**Stop.** Short: sl = max(high_i, L) + 0.3 × ATR14(H1)_i. Long: sl = min(low_i, L) − 0.3 × ATR14(H1)_i.
The stop bounds of §3 apply: stop < 6 pips or > 3 × ATR14(H1) is rejected.

**Target.** Structural R:R range **1.0 to 1.2**, resolved with the shared barrier set (Asian range,
previous-day high/low, unmitigated H1 and H4 swings), exactly as in §3. Round levels are **not**
added to the barrier set. If the nearest opposing barrier allows less than 1.0R, the setup is
rejected. Target = min(1.2, 0.92 × available R). If no opposing barrier exists, the target is 1.2R.

**Breakeven.** Not applicable: every target is ≤ 1.2R, below the 1.5R threshold in §3.

**Hold and limits.** Expiry is close_i + 72 h, then close at market. One open position per pair, and
at most one new setup per pair per UTC day. The §3 portfolio rules apply.

**No other filters.** No trend filter, no news filter, no session filter beyond the H1 active hours.

## 4. Statistics and gates

Per variant, pooled over the 22 tradeable pairs with the fixed parameters above. Reported for every
pair, development and holdout: trades, raw WR, decided WR (breakeven exits excluded), PF,
expectancy (R), Monte Carlo p95 drawdown, and the one-sided p-value.

- **p-value:** H0 = expectancy ≤ 0 after costs. Day-clustered bootstrap, 10,000 reps, seed 7.
- **Monte Carlo:** 1,000 shuffles at 1 % risk, p95 of max drawdown, per 12-month block. The holdout
  gate uses the holdout block. Development reports the worst and median block.

**Development gate (all required):** ≥ 200 trades; decided WR ≥ 60 %; PF ≥ 1.35; p < 0.05.

**Holdout gate (all required, opened once, only if development passes):** ≥ 30 trades; decided
WR ≥ 60 %; PF ≥ 1.35; expectancy > 0; Monte Carlo p95 ≤ 8.5 %.

A variant that passes both gates is ACTIVE on all 22 tradeable pairs, with no pair selection. The
per-pair live paper gate (≥ 20 closed trades → decided WR ≥ 60 % and PF ≥ 1.35) still applies. This
round changes nothing about the existing ACTIVE modules.

## 5. What is not allowed after this point

- Changing RN1, any parameter, spread, split, barrier set or gate above.
- Adding variants, or counting variants from this round under a different α.
- Opening the holdout twice, or opening it for a variant that failed development.
- Reading the holdout in development mode.
