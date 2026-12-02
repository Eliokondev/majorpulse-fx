# Research round 5: pre-registration (written 2 Dec 2026, before any round-5 data was loaded)

This file fixes every hypothesis, rule, parameter, data split and pass criterion **before** the
`history-long` data is read for this round. Nothing below may be changed after results are seen.
Anything added later is labelled "post-hoc" and cannot be promoted to ACTIVE on the basis of this
round.

Shared mechanics are those of `research/PREREGISTRATION.md` §1–3 and §5, unchanged: the 22-pair
tradeable universe and round-trip spreads, the adverse half-spread entry, the structural target
(92 % of runway, rejected below the minimum R:R), the M15 bid walk with stop-first ordering, one open
position per pair, at most one new setup per pair per UTC day, the portfolio exposure cap and 0.5R
correlated sizing, the day-clustered bootstrap and the 1,000-shuffle Monte Carlo. The data, the
development and holdout split, and the gates are the same as in `research/PREREGISTRATION_R4.md` §2
and §4.

## 0. Why this round exists

Rounds 1–4 tested trend pullbacks, London fix reversals, local-hours seasonality, session breakouts
and sweeps, Asian-range sweeps, Bollinger re-entry, RSI(2) pullbacks, and round-number rejection.
None of these conditions on how large the triggering bar is relative to normal volatility. Round 5
tests that one condition. The 60 % gate is not assumed to be reachable.

## 1. Hypothesis (one in total, so α = 0.05)

**Liquidity-shock reversion.** Bouchaud, Farmer and Lillo ("How markets slowly digest changes in
supply and demand", 2009) argue that order-flow price impact is transient and decays over time.
Mastromatteo, Benzaquen and Bouchaud (2014) report that impact is observed to decay, partly or
completely, after a large order flow ends. Hypothesis: a one-hour bar that is abnormally large for
current volatility and closes near its extreme is a liquidity shock. Part of its price impact
reverses over the next hours, so fading the shock at a 1.0–1.2R structural target has positive
expectancy after costs.

Limits stated in advance:

- The cited decay results concern large meta-orders. They do not directly describe single one-hour bars.
- Scheduled news also produces large bars, and news-driven moves may persist rather than revert.
- `data/news.json` covers only the current week, and the repository holds no historical economic
  calendar. No news filter can be applied to the development or holdout data. The test therefore
  includes news-driven bars. This is a known weakness of the test, not a hidden one.

Because one variant is tested, α = 0.05 / 1 = 0.05. The development window (2020-01 → 2025-11) has
been searched in rounds 1–4, so the development gate is a screen and the sealed holdout is the
decisive test.

## 2. Universe, data and split

As in `research/PREREGISTRATION_R4.md` §2: the 22 tradeable pairs, the `history-long` Dukascopy M15
bid data with H1 and H4 resampled from M15 (UTC, left-labelled), warm-up 2019, development signals
dated 2020-01-01 → 2025-11-30, and the sealed holdout dated 2025-12-01 → last bar. The holdout is
opened once, and only if the variant passes development, by `research/round5.py --open-holdout`,
which writes `research/results/R5_HOLDOUT_OPENED.json` and refuses to run a second time.

## 3. Rule LS1 (the only variant)

**Definitions.** For a closed H1 bar *i*, indexed by its open time, let t_close = open + 1 h,
R_i = high_i − low_i, and A_i = ATR14(H1) computed on the completed bar *i − 1*. Using A_i from bar
*i − 1* means the shock bar cannot raise its own threshold.

**Signal bar.** t_close between 07:00 and 17:00 UTC inclusive (`H1_ACTIVE_CLOSE_HOURS`). Skip bar *i*
if A_i is undefined or not positive.

**Shock.** R_i ≥ 2.0 × A_i, together with one of:

- **Upward shock → SELL (fade).** close_i > open_i and (close_i − low_i) ≥ 0.75 × R_i. The bar closes
  in its top quarter.
- **Downward shock → BUY (fade).** close_i < open_i and (high_i − close_i) ≥ 0.75 × R_i. The bar closes
  in its bottom quarter.

At most one setup per bar.

**Entry.** Market at close_i, shifted adversely by 0.5 × spread, as in §3 of the base pre-registration.

**Stop.** SELL: sl = high_i + 0.3 × A_i. BUY: sl = low_i − 0.3 × A_i. The bounds of §3 apply, with
A_i as the ATR: a stop under 6 pips or over 3 × A_i is rejected.

**Target.** Structural R:R range **1.0 to 1.2**, resolved with the shared barrier set (Asian range,
previous-day high/low, unmitigated H1 and H4 swings). Round levels are not added. A setup whose
nearest opposing barrier allows less than 1.0R is rejected. Target = min(1.2, 0.92 × available R);
if there is no opposing barrier, the target is 1.2R.

**Breakeven.** Not applicable: targets are ≤ 1.2R, below the 1.5R threshold.

**Hold and limits.** Expiry is t_close + 72 h, then close at market. One open position per pair, and
at most one new setup per pair per UTC day. The §3 portfolio rules apply.

**No other filters.** No trend filter, no news filter (see §1), and no session filter beyond the H1
active hours.

**Parameter provenance.** The thresholds 2.0 and 0.75, the 0.3 × ATR stop buffer, and the ATR
convention were fixed in this file before any round-5 data was read. They were not tuned on any data.

**Feasibility note (context, not a rule).** With a spread cost of about 0.1–0.2R per trade, the
PF ≥ 1.35 gate needs roughly 57–62 % wins at a 1.2R target. The 60 % decided win-rate gate and the
PF gate therefore test about the same thing at 1.2R. Round 4's RN1 measured 41 % wins at a similar
reward-to-risk.

*Clarification, 2 Dec 2026, made before any round-5 data was read: the 1.0R figure was removed from
this note. No rule, parameter or gate changed.*

## 4. Statistics and gates

As in `research/PREREGISTRATION_R4.md` §4, pooled over the 22 tradeable pairs with the fixed
parameters above. Reported for every pair, development and holdout: trades, raw WR, decided WR,
PF, expectancy (R), Monte Carlo p95 drawdown, and the one-sided p-value. The p-value is a
day-clustered bootstrap (10,000 reps, seed 7). Monte Carlo uses 1,000 shuffles at 1 % risk.

**Development gate (all required):** ≥ 200 trades; decided WR ≥ 60 %; PF ≥ 1.35; p < 0.05.

**Holdout gate (all required, opened once, only if development passes):** ≥ 30 trades; decided
WR ≥ 60 %; PF ≥ 1.35; expectancy > 0; Monte Carlo p95 ≤ 8.5 %.

A variant that passes both gates is ACTIVE on all 22 tradeable pairs, with no pair selection. The
per-pair live paper gate (≥ 20 closed trades → decided WR ≥ 60 % and PF ≥ 1.35) still applies. This
round changes nothing about the existing ACTIVE modules.

## 5. Procedure

1. This file is committed to `research/round5-liquidity-shock` before any round-5 data is read.
2. The LS1 generator is committed to the same branch before `history-long` is loaded for this round.
   The generator must implement §3 exactly. Round 4's harness (`research/round4.py`) is the template.
3. The development run covers 2020-01 → 2025-11. It is reported per pair and per year, as descriptive
   results only.
4. The holdout is opened only if development passes, and only once.
5. If development fails, the holdout stays sealed.

## 6. What is not allowed after this point

- Changing LS1, its thresholds (2.0, 0.75, 0.3), the ATR convention, spreads, the split or any gate.
- Testing the reverse (trend-continuation) version under this round's α. A reversal is a new hypothesis
  and needs its own pre-registration.
- Choosing a subset of pairs, years or spike sizes after seeing results.
- Opening the holdout twice, or opening it after a development failure.
- Reading the holdout in development mode.
