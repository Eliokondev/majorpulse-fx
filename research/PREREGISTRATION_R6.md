# Research round 6: pre-registration (written 2 Dec 2026, before any round-6 data was loaded)

This file fixes every hypothesis, rule, parameter, data split and pass criterion **before** the
`history-long` data is read for this round. Nothing below may be changed after results are seen.
Anything added later is labelled "post-hoc" and cannot be promoted to ACTIVE on the basis of this
round.

Shared mechanics are those of `research/PREREGISTRATION.md` §1 and §3, unchanged: the 22-pair
tradeable universe and round-trip spreads, the adverse half-spread entry, the structural target (92 %
of runway, rejected below the minimum R:R), the breakeven rule for targets of 1.5R and above, the M15
bid walk with stop-first ordering, one open position per pair, at most one new setup per pair per UTC
day, the portfolio exposure cap and 0.5R correlated sizing, the day-clustered bootstrap, and the
1,000-shuffle Monte Carlo. The data and the development and holdout split are those of
`research/PREREGISTRATION_R4.md` §2.

## 0. Target and gates

This round follows the owner's target change of 2 Dec 2026: **55 % decided win rate at structural R:R
1.3 to 2.0**. The profit-factor gate is unchanged at 1.35. The win-rate gate therefore changes from
60 % (rounds 3–5) to 55 % for this round only.

## 1. Hypothesis (one in total, so α = 0.05)

**Prior-day level acceptance (break and retest).** When price closes beyond the previous trading day's
high or low and then returns to that level, and the retest bar holds the level, the stops resting just
beyond the level tend to be cleared and the move continues. A continuation entry on the retest, at a
better price than a breakout entry, therefore reaches a 1.3–2.0R structural target more often than a
breakout trade would.

Basis: Osler (2003, *Journal of Finance* 58(5)) reports that stop-loss orders cluster just beyond
round numbers, and that trends tend to run once they cross such levels. This round extends that idea
to the prior-day extremes, which are widely watched but were not in Osler's sample. Applying it to
prior-day levels is an assumption of this round, not something the cited work shows.

The direction is continuation. Round 4 (RN1) faded rejections at round numbers. This round uses a
different level set, a different trigger (break then retest), and the opposite trade direction.

Limits stated in advance:

- The break-and-retest mechanism is assumed, not established, for prior-day extremes.
- A retest only trades if price pulls back to the level, so trend days with no pullback produce no trades.
- Scheduled news also produces breaks, and news-driven breaks may behave differently. No historical
  economic calendar is in the repository (`data/news.json` covers only the current week), so no
  news filter can be applied.

The development window (2020-01 → 2025-11) has been searched in rounds 1–5, so the development gate is a
screen and the sealed holdout is the decisive test.

## 2. Universe, data and split

As in `research/PREREGISTRATION_R4.md` §2: the 22 tradeable pairs, the `history-long` Dukascopy M15
bid data with H1 and H4 resampled from M15 (UTC, left-labelled), warm-up 2019, development signals
dated 2020-01-01 → 2025-11-30, and the sealed holdout dated 2025-12-01 → last bar. The holdout is
opened once, and only if the variant passes development, by `research/round6.py --open-holdout`, which
writes `research/results/R6_HOLDOUT_OPENED.json` and refuses to run a second time.

## 3. Rule PDR1 (the only variant)

**Levels.** `pdh` and `pdl` are the high and low of the previous trading UTC day (weekends skipped),
as produced by `engine/indicators.previous_day_levels` on the H1 bars. For a break at bar *j*, the level
L is the PDH (or PDL) of the UTC day on which bar *j* falls. L is fixed for that break. All comparisons
with bars *j − 1* to *k*, and the stop, use L, even when the retest falls on a later day.

**Break (long).** H1 bar *j* closes above PDH, and bar *j − 1* closed at or below PDH.
**Break (short).** H1 bar *j* closes below PDL, and bar *j − 1* closed at or above PDL.

**Retest (long).** Within the next three H1 bars, bar *k* (k = j+1, j+2 or j+3) is the first bar that
(a) has a low at or below PDH, (b) closes above PDH, and (c) comes after bars *j* to *k − 1*, all of which
closed above PDH. The retest must hold, so no earlier close may be back below the level.
**Retest (short).** Mirror: high at or above PDL, close below PDL, and bars *j* to *k − 1* all closed below PDL.

If no retest bar appears within three bars, there is no trade for that break.

**Signal bar.** Retest bar *k* with close time (open + 1 h) between 07:00 and 17:00 UTC inclusive.

**Entry.** Market at close_k, shifted adversely by 0.5 × spread, as in §3 of the base pre-registration.

**Stop.** Long: sl = min(low_k, PDH) − 0.3 × ATR14(H1)_k. Short: sl = max(high_k, PDL) + 0.3 × ATR14(H1)_k.

**Stop bounds (this round).** The stop distance, measured from the adverse-shifted entry, must be at least
**15 pips**, and at most 3 × ATR14(H1)_k. The 15-pip minimum replaces the 6-pip minimum of the base
pre-registration, to keep spread cost low. It was chosen before any data was read.

*Clarification, 2 Dec 2026, made before any round-6 data was read: the level L and the stop distance
convention above were stated ambiguously and are now fixed as written. No rule, parameter or gate changed.*

**Target.** Structural R:R range **1.3 to 2.0**, resolved with the shared barrier set (Asian range,
previous-day high/low, unmitigated H1 and H4 swings), as in §3 of the base pre-registration. Round
levels are not added. Target = min(2.0, 0.92 × available R). A setup whose nearest opposing barrier allows
less than 1.3R is rejected. If there is no opposing barrier, the target is 2.0R.

**Breakeven.** Targets of 1.5R and above use the shared breakeven rule (stop to entry + 0.5 pip once
price reaches +1R).

**Hold and limits.** Expiry is close_k + 72 h, then close at market. One open position per pair, and at most
one new setup per pair per UTC day. The §3 portfolio rules apply.

**No other filters.** No trend filter, no news filter, and no session filter beyond the signal-bar hours.

**Feasibility note (context, not a rule).** A retest entry sits closer to the level than a breakout entry,
so its stop may be closer to entry, which may help the win rate at a fixed target. For spread costs of
0.10 to 0.20R, the PF ≥ 1.35 gate needs roughly 55 to 60 % wins at a 1.3R target and roughly 44 to 47 % at
a 2.0R target. For example, at 2.0R and 0.15R cost, 46 % wins gives PF 1.35. The pooled win rate of the
existing families (33–41 %) sits below the 2.0R requirement. Round 5 found that small stops make spread
expensive, so the 15-pip minimum is there to cap cost.

**Parameter provenance.** The 15-pip minimum stop, the 0.3 ATR buffer, the three-bar retest window, and the
1.3–2.0R range were fixed in this file before any round-6 data was read. None was tuned on any data.

## 4. Statistics and gates

As in `research/PREREGISTRATION_R4.md` §4, pooled over the 22 tradeable pairs with the fixed parameters
above. Reported for every pair, development and holdout: trades, raw WR, decided WR, PF, expectancy (R),
Monte Carlo p95 drawdown, realised average spread cost in R, and the one-sided p-value. The p-value is a
day-clustered bootstrap (10,000 reps, seed 7). Monte Carlo uses 1,000 shuffles at 1 % risk.

**Development gate (all required):** ≥ 200 trades; decided WR ≥ 55 %; PF ≥ 1.35; p < 0.05.

**Holdout gate (all required, opened once, only if development passes):** ≥ 30 trades; decided WR ≥ 55 %;
PF ≥ 1.35; expectancy > 0; Monte Carlo p95 ≤ 8.5 %.

A variant that passes both gates is ACTIVE on all 22 tradeable pairs, with no pair selection. The
per-pair live paper gate (≥ 20 closed trades → decided WR ≥ 55 % and PF ≥ 1.35) applies to live use. This
round changes nothing about the existing ACTIVE modules.

## 5. Procedure

1. This file is committed to `research/round6-prior-day-retest` before any round-6 data is read.
2. The PDR1 generator is committed to the same branch before `history-long` is loaded for this round. It
   must implement §3 exactly. Round 5's harness (`research/round5.py`) is the template.
3. The development run covers 2020-01 → 2025-11. It is reported per pair and per year, as descriptive
   results only.
4. The holdout is opened only if development passes, and only once, and only with the owner's approval.
5. If development fails, the holdout stays sealed.

## 6. What is not allowed after this point

- Changing PDR1, its thresholds (15 pips, 0.3 ATR, 3-bar window, 1.3–2.0R), the level definition, spreads,
  the split, or any gate.
- Testing the reverse (break-and-fade) version under this round's α. That is a new hypothesis and needs its
  own pre-registration.
- Choosing a subset of pairs, years or break sizes after seeing results.
- Opening the holdout twice, or opening it after a development failure.
- Reading the holdout in development mode.
