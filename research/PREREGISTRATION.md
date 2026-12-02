# Research round 3: pre-registration (written 2 Dec 2026, before any round-3 data was loaded)

This file fixes every hypothesis, rule, parameter, data split and pass criterion **before** the
long-history data (`history-long` branch, Dukascopy M15 bid, 2019-01-01 → present, 28 pairs) is
read. Nothing below may be changed after results are seen. Anything added later is labelled
"post-hoc" and cannot be promoted to ACTIVE on the basis of this round.

## 1. Universe

**Tradeable (22):** the 10 G10 pairs plus AUD/JPY, CAD/JPY, CHF/JPY, NZD/JPY, EUR/AUD, EUR/CAD,
EUR/CHF, GBP/AUD, GBP/CAD, GBP/CHF, AUD/NZD, AUD/CAD.

**Strength-matrix only (6):** AUD/CHF, CAD/CHF, NZD/CAD, NZD/CHF, EUR/NZD, GBP/NZD.

Round-trip spreads (pips), charged on every trade, plus half-spread adverse entry slippage on all
H1-family entries (existing spec v2 convention):

| Pair | Spread | Pair | Spread | Pair | Spread |
|---|---|---|---|---|---|
| EUR/USD | 1.5 | EUR/GBP | 2.0 | EUR/CAD | 2.8 |
| GBP/USD | 1.6 | EUR/JPY | 2.1 | EUR/CHF | 2.2 |
| USD/JPY | 1.5 | GBP/JPY | 2.5 | GBP/AUD | 3.5 |
| USD/CAD | 1.8 | AUD/JPY | 2.2 | GBP/CAD | 3.8 |
| AUD/USD | 1.6 | CAD/JPY | 2.6 | GBP/CHF | 3.5 |
| USD/CHF | 1.8 | CHF/JPY | 3.0 | AUD/NZD | 3.0 |
| NZD/USD | 1.9 | NZD/JPY | 2.8 | AUD/CAD | 2.6 |
| | | EUR/AUD | 2.8 | | |

## 2. Data split (fixed)

- Source: Dukascopy M15 **bid** candles; H1/H4/D1 resampled from M15 (UTC, left-labelled).
- Warm-up: 2019-01-01 → 2019-12-31 (indicators only, no trades scored).
- **Development:** signals dated 2020-01-01 → 2025-11-30.
- **Sealed holdout:** signals dated 2025-12-01 → last available bar. Opened **once**, only for
  variants that pass development, by `research/round3.py --open-holdout`, which writes
  `research/results/HOLDOUT_OPENED.json` and refuses to run a second time.
- Caveat stated up front: the last ~36 months of the 10 G10 pairs were already searched in
  rounds 1–2 and spec v2. For the *new* families that does not bias selection (they were never
  run). For the re-tests of D / S1 / S2 the G10 part of the holdout is contaminated; their clean
  evidence is the 12 new crosses and 2020–2023.

## 3. Shared mechanics (all new families)

- Signals on **closed** bars only. Higher-timeframe values are used only after their bar closes.
- Entry = signal-bar close ± 0.5 × spread (adverse). Stop distance < 6 pips → reject;
  stop distance > 3 × ATR14(H1) → reject.
- **Structural target (never forced):** runway = distance from entry to the nearest opposing
  barrier; available R = runway / risk; target = min(max R:R, 0.92 × available R);
  reject if target < min R:R. If no opposing barrier exists in the lookback, target = max R:R.
- **Barrier set** (nearest one wins): today's Asian range high/low (00:00–06:00 UTC),
  previous-day high/low, unmitigated H1 fractal swings (order 3, 10-day lookback), unmitigated H4
  fractal swings (order 2, 30-day lookback) — the engine's existing `collect_barriers` set.
  Family F uses its own structural target (the pre-fix starting price), see below.
- **Breakeven:** targets ≥ 1.5R move the stop to entry + 0.5 pip once price reaches +1R.
- Trades walked on **M15 bid** bars after the signal; if stop and target are both inside one
  M15 candle the **stop is hit first**. Round-trip spread deducted in R from every trade.
- One open position per pair at a time; at most one new trade per pair per UTC day per variant.
- Portfolio (used for Monte Carlo and live): max 2 open trades per currency; a trade that
  overlaps an open trade in the same correlation group is sized 0.5R.

## 4. Hypotheses (12 in total → Bonferroni α = 0.05 / 12 = 0.00417)

### Family T — daily trend continuation, H1 pullback entries (4 variants)
Rationale: time-series momentum in currencies at 1–12 month horizons (Moskowitz, Ooi & Pedersen
2012; Menkhoff et al. 2012); entering on an intraday pullback improves the entry price.

- Daily trend up: D1 close > EMA50(D1) **and** EMA20(D1) > EMA50(D1) (completed D1 bars). Down: mirror.
- H1 signal bar *i* closes between 07:00 and 17:00 UTC.
- Long trigger: min(low[i-3..i]) ≤ EMA20(H1)[i]; close[i] > open[i]; close[i] > high[i-1];
  close[i] > EMA20(H1)[i]. Short: mirror.
- Stop: min(low[i-3..i]) − 0.3 × ATR14(H1)[i] (long; mirror for short).
- Max hold 72 h, then close at market.

| ID | Difference from base | R:R range |
|---|---|---|
| T1 | base | 1.0–2.0 |
| T2 | base | 1.3–2.0 |
| T3 | base + daily ATR14 percentile rank over trailing 250 D1 bars in [0.20, 0.80] | 1.0–2.0 |
| T4 | trend = sign of 60-day D1 return, which must agree with D1 close vs EMA50(D1) | 1.0–2.0 |

### Family F — WM/Reuters 4 pm London fix reversal (3 variants)
Rationale: fix-related order flow pushes price into the 16:00 London benchmark and part of the move
reverses afterwards (Melvin & Prins 2015; Evans 2018).

- T_fix = 16:00 Europe/London converted to UTC (15:00 UTC in BST, 16:00 UTC in GMT).
- Pre-fix window: the four M15 bars in [T_fix − 60 min, T_fix). Start = open of the first bar;
  Hi/Lo = window high/low; Close = close of the last bar; m = Close − Start.
- ATR = ATR14 of the last completed H1 bar at T_fix.
- If m ≥ k × ATR → SELL (fade); if m ≤ −k × ATR → BUY.
- Stop: window high + 0.3 × ATR (sell) / window low − 0.3 × ATR (buy).
- Structural target: barrier = Start (the pre-fix price); R:R range 1.0–2.0, same 0.92 rule.
- Close at market at 21:00 UTC if unresolved.

| ID | Days | k |
|---|---|---|
| F1 | every weekday | 0.5 |
| F2 | last weekday of each month only | 0.3 |
| F3 | every weekday | 1.0 |

### Family S — local-trading-hours seasonality (2 variants)
Rationale: currencies tend to depreciate during their home market's trading hours and appreciate
outside them (Breedon & Ranaldo 2013). Regions: Europe = EUR, GBP, CHF; Americas = USD, CAD;
Asia-Pacific = JPY, AUD, NZD. Only pairs whose two currencies are in different regions qualify.

- S1 (Europe-only hours): signal at the H1 bar closing 08:00 UTC; **sell the European currency**
  against a non-European one; pairs where neither currency is European are skipped.
  Close at market at 12:00 UTC.
- S2 (Americas-only hours): signal at the H1 bar closing 17:00 UTC; **buy the non-American
  currency** against USD/CAD; pairs with no American currency, or both, are skipped.
  Close at market at 21:00 UTC.
- Stop: 1.0 × ATR14(H1) from entry. Target: shared barrier set, R:R 1.0–2.0.

### Re-tests of the existing ACTIVE modules (3)
Exact current production rules and parameters, pooled across all 22 tradeable pairs:
**D** (H1 trend pullback, M15 entries, R:R tiers 1.3/1.5/2.0), **S1_BREAKOUT**, **S2_SWEEP**.

## 5. Statistics and gates

Per variant, pooled over all 22 tradeable pairs with one fixed parameter set (no per-pair tuning,
no pair selection). Reported for every variant and every pair, development and holdout:
trades, raw WR (net R > 0), decided WR (breakeven exits excluded), PF, expectancy (R),
Monte Carlo p95 drawdown, and the one-sided p-value below.

- **p-value:** H0 = expectancy ≤ 0 after costs. Day-clustered bootstrap (resample UTC trading
  days with replacement, 10,000 reps, seed 7); p = share of bootstrap means ≤ 0 after centring
  on H0.
- **Monte Carlo:** 1,000 shuffles of the portfolio R sequence (after exposure cap and 0.5R
  sizing) at 1 % risk; p95 of max drawdown. Computed per 12-month block; the gate uses the
  holdout block, and development reports the worst and median block.

**Development gate (all required):** ≥ 200 trades; decided WR ≥ 60 %; PF ≥ 1.35;
p < 0.00417.

**Holdout gate (all required, opened once):** ≥ 30 trades; decided WR ≥ 60 %; PF ≥ 1.35;
expectancy > 0; Monte Carlo p95 ≤ 8.5 %.

A variant that passes both is ACTIVE on **all 22 tradeable pairs** (no cherry-picking). The
per-pair live paper gate (≥ 20 closed trades → decided WR ≥ 60 % and PF ≥ 1.35) still applies.

**Existing modules:** if the pooled development **or** holdout PF of D, S1_BREAKOUT or S2_SWEEP
is below 1.0, that module is considered proven worse and is quarantined on its current pair;
otherwise it keeps its existing per-pair status and gate.

## 6. What is not allowed after this point
- Changing any rule, parameter, spread, split, or gate above.
- Adding variants and counting them under this α.
- Opening the holdout twice, or for variants that failed development.
