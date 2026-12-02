# MajorPulse FX Terminal — Build & Maintenance Prompt, Spec v3 (2 Dec 2026)

> **Status, stated before anything else.** The owner's target (signals on all 10 G10 pairs with a verified ≥ 60 %
> out-of-sample win rate at R:R 1:1.0–1:2.0 after costs) is **not achieved**. Research round 3 tested 12
> pre-registered strategy variants pooled across 22 pairs on 2020–2025 data, and **none passed**. Every variant lost
> money after costs (PF 0.53–0.80). The three modules that were ACTIVE under spec v2 lose money when their unchanged rules
> are applied to all 22 pairs, so they are quarantined. **The best configuration that genuinely passes is: no
> ACTIVE modules.** The terminal runs in strict "Scanning" mode and publishes nothing until a strategy passes the
> protocol in §6. This prompt specifies that system exactly, so it can be rebuilt or maintained, and so the next research
> round starts from a clean, sealed holdout.

---

## 1. Objective

- A fully automated forex signals terminal with **$0/month** infrastructure: GitHub Actions (public repo → unlimited
  minutes), GitHub Pages, and free, keyless data feeds. TwelveData is an optional third feed and needs a free key.
- **Coverage target:** the 10 G10 pairs, EUR/USD, GBP/USD, USD/JPY, USD/CAD, AUD/USD, USD/CHF, NZD/USD, EUR/GBP,
  EUR/JPY and GBP/JPY, each covered by at least one ACTIVE module. **Currently 0 of 10 are covered.**
- **Quality target:** decided win rate ≥ 60 % out of sample after costs; structural R:R from 1:1.0 to 1:2.0. The target
  is never placed beyond the nearest structural barrier, and an R:R is never forced.
- **Frequency target:** ideally daily signals. **Currently none.**
- **Honesty rules:** every number on the site comes from real data with costs applied; demo data is labelled DEMO;
  gates and the cost model are never loosened to manufacture a pass.

## 2. Pair configuration (`engine/config.py`)

Pip size is 0.01 for JPY-quoted pairs and 0.0001 otherwise. The spread is the round-trip cost, in pips, deducted from
every trade. Yahoo symbol = `BASEQUOTE=X`; Dukascopy code = `BASE-QUOTE`.

| Pair | Pip | Spread | Category | G10 | Tradeable | Strategies routed (all currently QUARANTINED) |
|---|---|---|---|---|---|---|
| EUR/USD | 0.0001 | 1.5 | MAJOR | ✓ | ✓ | S1_BREAKOUT, S2_SWEEP, D |
| GBP/USD | 0.0001 | 1.6 | MAJOR | ✓ | ✓ | S1_BREAKOUT, S2_SWEEP, D |
| USD/JPY | 0.01 | 1.5 | MAJOR | ✓ | ✓ | S1_BREAKOUT, S3_REVERSION, D |
| USD/CAD | 0.0001 | 1.8 | MAJOR | ✓ | ✓ | S3_REVERSION, S2_SWEEP |
| AUD/USD | 0.0001 | 1.6 | MAJOR | ✓ | ✓ | S2_SWEEP, S3_REVERSION, D |
| USD/CHF | 0.0001 | 1.8 | MAJOR | ✓ | ✓ | S3_REVERSION, S1_BREAKOUT |
| NZD/USD | 0.0001 | 1.9 | MAJOR | ✓ | ✓ | S2_SWEEP, S1_BREAKOUT, D |
| EUR/GBP | 0.0001 | 2.0 | CROSS | ✓ | ✓ | S3_REVERSION, S2_SWEEP |
| EUR/JPY | 0.01 | 2.1 | CROSS | ✓ | ✓ | S1_BREAKOUT, S2_SWEEP, D |
| GBP/JPY | 0.01 | 2.5 | CROSS | ✓ | ✓ | S1_BREAKOUT, S2_SWEEP, D |
| AUD/JPY | 0.01 | 2.2 | CROSS | | ✓ | — (pooled-evidence pair) |
| CAD/JPY | 0.01 | 2.6 | CROSS | | ✓ | — |
| CHF/JPY | 0.01 | 3.0 | CROSS | | ✓ | — |
| NZD/JPY | 0.01 | 2.8 | CROSS | | ✓ | — |
| EUR/AUD | 0.0001 | 2.8 | CROSS | | ✓ | — |
| EUR/CAD | 0.0001 | 2.8 | CROSS | | ✓ | — |
| EUR/CHF | 0.0001 | 2.2 | CROSS | | ✓ | — |
| GBP/AUD | 0.0001 | 3.5 | CROSS | | ✓ | — |
| GBP/CAD | 0.0001 | 3.8 | CROSS | | ✓ | — |
| GBP/CHF | 0.0001 | 3.5 | CROSS | | ✓ | — |
| AUD/NZD | 0.0001 | 3.0 | CROSS | | ✓ | — |
| AUD/CAD | 0.0001 | 2.6 | CROSS | | ✓ | — |
| AUD/CHF | 0.0001 | 2.4 | CROSS | | strength only | — |
| CAD/CHF | 0.0001 | 2.8 | CROSS | | strength only | — |
| NZD/CAD | 0.0001 | 3.2 | CROSS | | strength only | — |
| NZD/CHF | 0.0001 | 3.2 | CROSS | | strength only | — |
| EUR/NZD | 0.0001 | 3.6 | CROSS | | strength only | — |
| GBP/NZD | 0.0001 | 4.5 | CROSS | | strength only | — |

- **Tokyo candidates** (Tokyo session allowed for M15 modules only if separately validated): USD/JPY, AUD/USD,
  NZD/USD, EUR/JPY, GBP/JPY.
- **Policy:** if a strategy ever passes the pooled protocol (§6), it is routed to **all 22 tradeable pairs**, with no
  cherry-picking of pairs.

## 3. Strategy rules

### 3.0 Shared definitions
- **Bars:** UTC, labelled by open time. H1, H4 and D1 are resampled from M15 (left-closed, left-labelled).
  A signal is evaluated on a **closed** bar; its signal time is the bar's close (open + bar length).
- **No look-ahead:** a higher-timeframe value labelled *t* is available only from *t* + its length (`indicators.align_htf`).
- **Indicators:**
  - EMA(n) = `ewm(span=n, adjust=False)`.
  - RSI(14) and ATR(14) use Wilder smoothing (α = 1/14); ADX(14) is Wilder.
  - Bollinger bands = SMA20 ± k·σ (population σ).
- **Levels:**
  - Asian range = high/low of 00:00–06:00 UTC, exposed only on bars opening at or after 06:00.
  - PDH/PDL = previous UTC day's high/low.
  - Fractal swing of order k: a strict extreme with k bars each side, confirmed at the close of bar i+k.
  - **Unmitigated** = not traded through on any **closed M15 bar** between the swing bar's end and now
    (spec v3 fix: the forming HTF bar is never read).
- **Barrier set** (`collect_barriers`):
  - today's Asian high/low;
  - PDH/PDL;
  - unmitigated H1 swings (order 3, 10-day lookback);
  - unmitigated H4 swings (order 2, 30-day lookback).
  - Only levels strictly beyond entry in the trade's direction count; the nearest one is the barrier.
- **Fills and costs:**
  - Bid candles throughout.
  - H1-family entries take half-spread adverse slippage: entry = close + d·0.5·spread·pip, with d = +1 buy / −1 sell.
  - The round-trip spread is deducted from every trade in R: r = (exit − entry)·d / risk − spread·pip / risk.
  - If the stop and target are both inside one candle, the stop is assumed hit first.
- **Breakeven:** when enabled, the stop moves to entry + d·offset once price reaches +1R.

### 3.1 Modules in production code (all QUARANTINED; exact rules kept so the nightly validator keeps auditing them)

**D: H1 Trend Pullback, M15 entries** (`signal_engine.strategy_d`). Parameters: adx_min = 25, look = 4, body = 0.6,
tol = 0.3, h4 = False, sl_atr = 0.5, route = True (EUR/JPY's walk-forward-selected live values; the nightly walk-forward
may pick body ∈ {0.5, 0.6}, h4 ∈ {T, F}, sl_atr ∈ {0.2, 0.5} on train data only).
- **Sessions:**
  - London 07:00–10:30 UTC and NY 12:30–16:30 UTC.
  - Tokyo 00:30–03:30 UTC only on Tokyo-candidate pairs, and only if validated.
  - At most one trade per (UTC day, session).
- **Trend:**
  - Up: H1 close > H1 EMA50 > H1 EMA200, and H1 ADX14 > 25.
  - Down: mirror.
  - If h4 = True, the H4 state must also agree (close > EMA50 > EMA200 on H4).
- **Long trigger** (M15 bar i):
  - min(low[i−3..i]) ≤ EMA20(M15)[i];
  - min(low[i−3..i]) ≥ EMA50(M15)[i] − 0.3·ATR14(M15)[i];
  - close > open;
  - (close − open)/(high − low) ≥ 0.6;
  - close > EMA20(M15).
  - Short: mirror.
- **Route filter:**
  - USD pairs need the DXY gate: USD-quote longs need `usd_bear_ok`; USD-base longs need `usd_bull_ok`.
    - `usd_bear_ok` = DXY H1 close < EMA50, **or** a rejected 20-bar resistance (high ≥ prior 20-bar max, close
      below it, upper wick > 60 % of range), **or** a bearish RSI divergence. `usd_bull_ok` is the mirror.
  - Crosses need H4 leg structure: at least one USD leg aligned and no leg opposed (legs: X/Y = X/USD × USD/Y).
- **Stop:** entry − d·max(|entry − swing| + 0.5·ATR14(M15), 0.8·ATR14(M15)), where swing = the extreme of the last
  5 M15 bars.
- **Target:**
  - Tiers {1.3, 1.5, 2.0}.
  - Available R = (|barrier − entry| − 1.5 pips) / risk.
  - Reject if available R < 1.3; otherwise take the largest tier ≤ available R.
  - No barrier → 2.0.
  - Breakeven (+0) at +1R only for the 2.0 tier.
- **Expiry:** close at market at session end (London 16:30, NY 21:00, Tokyo 09:00 UTC).

**S1_BREAKOUT: H1 session breakout and first pullback** (`h1_strategies.s1_breakout`). Evaluated on H1 bars closing
07:00–17:00 UTC; bars i−2, i−1 and i must be on the same UTC day.
- **Long:**
  - close[i] > H1 EMA200;
  - strength-rank Δ (base − quote) ≥ 25;
  - close[i−2] > Asian high;
  - low[i−1] ≤ close[i−2];
  - close[i−1] > Asian midpoint;
  - close[i] > high[i−1].
  - Short: mirror.
- **Stop:** min(low[i−1], low[i]) − 1.3·ATR14(H1). Mirror for shorts.
- **Barrier:** max(PDH, highest high of the prior 120 H1 bars) (shorts: min(PDL, 120-bar low)).
- **Target:** R:R 1.2–2.0 via the runway rule (§3.2).

**S2_SWEEP: PDH/PDL sweep reversal** (`h1_strategies.s2_sweep`). Evaluated on H1 bars closing 07:00–17:00 UTC.
- **Sell:**
  - high > PDH and close < PDH;
  - upper wick ≥ 40 % of range;
  - RSI14 ≥ 64.
  - Stop: high + 1.0·ATR14.
  - Barrier: PDL if close > PD midpoint, else the 48-bar swing low.
- **Buy:** mirror (RSI ≤ 36). R:R 1.0–1.8.

**S3_REVERSION: Bollinger range reversion** (`h1_strategies.s3_reversion`). Evaluated on H1 bars closing
07:00–17:00 UTC, with ADX14 < 23.
- **Buy:** close[i−1] < lower band(20, 2.0), close[i] > lower band, RSI14 < 42.
  - Stop: min(low[i−1], low[i]) − 1.2·ATR14.
  - Barrier: SMA20.
- **Sell:** mirror (RSI > 58). R:R 1.0–1.5.

**Shared H1 rules (S1–S3):**
- Stops under 6 pips are rejected.
- Breakeven (+0.5 pip) at +1R when the target is ≥ 1.5R.
- Trades are walked on H1 bars; unresolved after 72 h → close at market.

**Retired spec v1 modules A/B/C (M15):** the code remains in `signal_engine.py`, but no pair routes to them.

### 3.2 Runway rule (H1 and v3 families)
- runway = (barrier − entry)·d; available R = runway / risk.
- target = min(max R:R, round(0.92 × available R, 2)).
- Reject if available R < min R:R or target < min R:R.
- v3 families only: with no barrier in the lookback, target = max R:R.

### 3.3 Spec v3 research families (pre-registered; all failed development; code in `engine/v3_strategies.py`)
Shared v3 rules:
- Stop < 6 pips or > 3·ATR14(H1) → reject.
- Breakeven (+0.5 pip) at +1R for targets ≥ 1.5R.
- Walked on **M15** bars.
- One open position per pair; at most one new trade per pair per UTC day.

**T1–T4: daily trend + H1 pullback.**
- Daily trend up: D1 close > EMA50(D1) and EMA20(D1) > EMA50(D1). D1 = completed UTC days, weekend stubs dropped.
- H1 bar i closes 07:00–17:00 UTC.
- Long trigger: min(low[i−3..i]) ≤ EMA20(H1)[i], close > open, close > high[i−1], close > EMA20(H1).
- Stop: min(low[i−3..i]) − 0.3·ATR14(H1).
- Barrier set from §3.0. Max hold 72 h.
- Variants:
  - T1: R:R 1.0–2.0.
  - T2: R:R 1.3–2.0.
  - T3: T1 + daily ATR14 percentile over 250 D1 bars ∈ [0.2, 0.8].
  - T4: trend = sign of the 60-day D1 return, agreeing with D1 close vs EMA50.

**F1–F3: 4 pm London fix reversal.**
- T_fix = 16:00 Europe/London in UTC.
- Pre-fix window = the four M15 bars in [T_fix − 60 min, T_fix).
- m = last close − first open.
- If m ≥ k·ATR14(H1) → sell; if m ≤ −k·ATR14(H1) → buy.
- Stop: window extreme ± 0.3·ATR.
- Barrier: the first open (the pre-fix price). R:R 1.0–2.0. Close at 21:00 UTC.
- Variants:
  - F1: k = 0.5, daily.
  - F2: k = 0.3, last weekday of the month only.
  - F3: k = 1.0, daily.

**SE1/SE2: local-hours seasonality.**
- Regions: EUR/GBP/CHF = Europe; USD/CAD = Americas; JPY/AUD/NZD = Asia-Pacific. Only pairs whose two currencies are in
  different regions trade.
- SE1: at the H1 close of 08:00 UTC, sell the European currency; exit at 12:00 UTC.
- SE2: at the H1 close of 17:00 UTC, buy the non-American currency against USD/CAD; exit at 21:00 UTC.
- Stop: 1.0·ATR14(H1). Barrier set from §3.0. R:R 1.0–2.0.

## 4. Filters (live scanner)

- **Strength matrix:**
  - 24-hour % ROC of **all 28 pairs**, netted per currency (+ when the currency is base, − when quote) and averaged
    over its 7 pairs.
  - Cross-sectionally rank-normalised to +100 (strongest) … −100 (weakest).
  - A composite z-score matrix (40 % 4h ROC, 40 % 24h ROC, 20 % EMA20 slope; tanh-squashed) is also published.
  - A missing cross feed is skipped.
- **DXY:** Yahoo `DX-Y.NYB`; if unavailable, a synthetic ICE basket (EUR −0.576, JPY 0.136, GBP −0.119, CAD 0.091,
  CHF 0.036; SEK omitted). Backtests always use the synthetic DXY.
- **News blackout:**
  - ForexFactory weekly JSON (faireconomy mirrors).
  - High-impact events block that currency's pairs from 30 minutes before to 15 minutes after.
  - If the feed is unavailable, every signal is blocked (fails closed).
- **Portfolio exposure cap:**
  - At most 2 open signals per currency.
  - A signal that overlaps an open signal in its correlation group is sized 0.5R.
  - Correlation groups:
    - EUR/USD + GBP/USD;
    - AUD/USD + NZD/USD;
    - EUR/JPY, GBP/JPY, AUD/JPY, CAD/JPY, CHF/JPY, NZD/JPY;
    - USD/CHF, EUR/CHF, GBP/CHF;
    - EUR/AUD + GBP/AUD;
    - EUR/CAD + GBP/CAD;
    - AUD/NZD + AUD/CAD.
- **Feed failure rule:** abort the scan if a DXY leg is missing, more than 3 G10 feeds are down, or more than 8 feeds
  are down in total.
- **Staleness:** market signals older than 45 minutes are dropped; the scanner re-checks the last 8 closed M15 bars.
- **Pooled-evidence quarantine:** strategies listed in `C.POOLED_QUARANTINE` (D, S1_BREAKOUT, S2_SWEEP) are never
  published, whatever the per-pair validation says.

## 5. Cost model and fill assumptions

- **Spreads:** per pair, as in §2: G10 1.5–2.5 pips; added crosses 2.2–3.8; strength-only 2.4–4.5.
- **Charges:**
  - The round-trip spread is charged on every trade.
  - H1-family entries also pay 0.5 × spread of adverse slippage, so the effective cost is 1.5 × spread.
- **Fills:** bid candles. If the stop and target fall inside the same candle, the stop is hit first.
- **Breakeven exits:** they count as trades (slightly negative after the spread) but are excluded from the **decided**
  win rate.
- **Data:**
  - Dukascopy M15 bid for history.
  - Live chain: Yahoo 15m (60 days) → Dukascopy → TwelveData (optional).
  - Sanity check: within 3 % of the Frankfurter ECB reference.

## 6. Validation protocol and gates

Three layers. A module publishes only if **every** applicable layer passes.

1. **Pooled research gate** (required for any new strategy; `research/PREREGISTRATION.md`, `research/round3.py`):
   - **Pre-registration:** write the rules, parameters, splits and gates to a file and commit it **before** loading
     data. No changes afterwards.
   - **Pooling:** one fixed parameter set on **all 22 tradeable pairs**; no per-pair tuning or selection.
   - **Splits:** warm-up 2019; **development 2020-01-01 → 2025-11-30**; **sealed holdout 2025-12-01 → latest**.
   - **Development gate:**
     - ≥ 200 trades;
     - decided WR ≥ 60 %;
     - PF ≥ 1.35;
     - **day-clustered bootstrap** p-value (H0: expectancy ≤ 0; 10,000 resamples of UTC days; seed 7) < 0.05 / N,
       where N is the number of hypotheses in the round (Bonferroni; N = 12 in round 3).
   - **Holdout:**
     - Opened **once**, only for development passers, by `--open-holdout`. This writes
       `research/results/HOLDOUT_OPENED.json` and refuses a second run.
     - Gate: ≥ 30 trades, decided WR ≥ 60 %, PF ≥ 1.35, expectancy > 0, and Monte Carlo p95 drawdown ≤ 8.5 % on the
       pooled portfolio (exposure cap applied, correlated trades at 0.5R, 1,000 shuffles, 1 % risk).
   - **Existing modules:** a module whose unchanged rules give a pooled development or holdout PF < 1.0 is quarantined
     (`POOLED_QUARANTINE`).
   - **Holdout status:** **sealed and unused as of 2 Dec 2026.**
2. **Nightly per-module validation** (`engine/validator.py`, unchanged gates):
   - **H1 modules:** the last 730 days of H1, 70 % in-sample / 30 % out-of-sample. The out-of-sample part needs
     ≥ 15 trades, decided WR ≥ 60 %, PF ≥ 1.35 and MC p95 DD ≤ 8.5 %.
   - **M15 modules:** a 36-month rolling walk-forward (9-month train / 3-month test, stepped 3 months; parameters chosen
     on train data only). The test periods need ≥ 30 trades, WR ≥ 60 %, PF ≥ 1.45 and MC p95 DD ≤ 8 %.
   - **Monte Carlo:** 1,000 shuffles of the out-of-sample R sequence at 1 % risk.
3. **Live paper gate:** after a module's first 20 closed paper trades, the same win-rate and PF thresholds apply to live
   results; failure quarantines the module.

## 7. Verified results (real data, costs included)

- **Data:** Dukascopy M15 bid, 2019-01-01 22:00 → 2026-12-02 10:30 UTC, 28 pairs, about 197k bars each.
- **Quality checks:** no failed download chunks; one missing weekday (1 Jan 2019); crosses agree with their USD legs to
  a median of 0.1–0.7 bp.
- **Scope:** development period 2020-01-01 → 2025-11-30. **Holdout not opened**, because nothing passed development.
- **IS/OOS columns:** a descriptive split of the development period: IS = 2020-01 → 2024-02-21, OOS = 2024-02-21 →
  2025-11-30. The rules were fixed in advance, so no fitting happened on either part.

### 7.1 Pooled per strategy (22 pairs)

| Variant | Trades | Raw WR | Decided WR | PF | Exp. (R) | p-value | MC p95 DD (worst / best 12-month block) | IS PF | OOS PF | G10-only PF | Crosses PF | Signals/day | Gate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| T1 Daily trend + H1 pullback | 3,805 | 32.1% | 36.6% | 0.73 | −0.162 | 1.000 | 76.7% / 41.9% | 0.75 | 0.68 | 0.78 | 0.68 | 2.5 | fail |
| T2 (min 1:1.3) | 2,724 | 27.4% | 33.1% | 0.72 | −0.167 | 1.000 | 65.9% / 33.6% | 0.73 | 0.70 | 0.77 | 0.68 | 1.8 | fail |
| T3 (vol band) | 1,783 | 31.5% | 36.1% | 0.70 | −0.179 | 1.000 | 55.6% / 29.6% | 0.72 | 0.65 | 0.74 | 0.67 | 1.2 | fail |
| T4 60d momentum + H1 pullback | 3,661 | 32.5% | 37.1% | 0.74 | −0.150 | 1.000 | 75.0% / 41.1% | 0.76 | 0.70 | 0.81 | 0.69 | 2.4 | fail |
| F1 4pm fix reversal (k 0.5) | 11,058 | 32.4% | 37.1% | 0.59 | −0.271 | 1.000 | 98.5% / 95.0% | 0.61 | 0.53 | 0.66 | 0.54 | 7.2 | fail |
| F2 Month-end fix (k 0.3) | 747 | 29.6% | 35.5% | 0.62 | −0.242 | 0.999 | 33.0% / 12.7% | 0.58 | 0.77 | 0.74 | 0.52 | 0.5 | fail |
| F3 4pm fix reversal (k 1.0) | 7,472 | 28.6% | 34.1% | 0.57 | −0.284 | 1.000 | 96.5% / 86.7% | 0.60 | 0.51 | 0.63 | 0.53 | 4.9 | fail |
| SE1 Europe-hours seasonality | 8,305 | 32.8% | 36.3% | 0.60 | −0.244 | 1.000 | 95.1% / 81.7% | 0.63 | 0.54 | 0.64 | 0.57 | 5.4 | fail |
| SE2 Americas-hours seasonality | 10,079 | 37.0% | 38.3% | 0.53 | −0.211 | 1.000 | 92.3% / 85.6% | 0.54 | 0.50 | 0.61 | 0.43 | 6.6 | fail |
| D H1 trend pullback (was ACTIVE, EUR/JPY) | 3,704 | 36.3% | 40.2% | 0.75 | −0.125 | 1.000 | 65.9% / 44.4% | 0.77 | 0.68 | 0.81 | 0.65 | 2.4 | fail → quarantined |
| S1_BREAKOUT (was ACTIVE, NZD/USD) | 3,136 | 33.6% | 37.6% | 0.80 | −0.113 | 1.000 | 57.9% / 29.8% | 0.82 | 0.75 | 0.81 | 0.79 | 2.0 | fail → quarantined |
| S2_SWEEP (was ACTIVE, EUR/JPY) | 1,874 | 28.8% | 35.1% | 0.77 | −0.135 | 1.000 | 58.0% / 36.4% | 0.77 | 0.76 | 0.78 | 0.76 | 1.2 | fail → quarantined |

- **Gross edge:** before costs, every family is roughly breakeven (−0.06R to +0.06R per trade). The largest gross effect
  is the fix reversal at +0.03 to +0.06R, and its ~11-pip median stops make costs about 0.2R per trade.
- **Cell count:** 240 variant × pair cells. **0** reach decided WR ≥ 60 % with PF ≥ 1.35 and ≥ 30 trades; **18** have PF > 1.
- **EUR/JPY D on its own pair, 2020–25:** 201 trades, decided WR 44 %, PF 0.95. By year: PF 0.60 (2020), 1.23, 0.88, 0.74,
  1.46, 1.35 (2025). The spec v2 pass (61 trades, 60.7 %, PF 2.02) came from the favourable 2024–26 window.

### 7.2 Per pair × strategy (development period: trades / decided WR / PF; "—" = rule does not route that pair)

Raw WR, expectancy, Monte Carlo drawdown and the IS/OOS split for every cell are in `research/results/ROUND3_REPORT.md`
(generated by `python -m research.report_round3`). Trade log: `research/results/dev_trades.csv.gz`.

| Pair | T1 | T2 | T3 | T4 | F1 | F2 | F3 | SE1 | SE2 | D | S1_BREAKOUT | S2_SWEEP |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EUR/USD | 215 / 43% / 0.94 | 157 / 40% / 0.95 | 81 / 43% / 0.98 | 197 / 44% / 0.99 | 533 / 39% / 0.76 | 42 / 24% / 0.36 | 391 / 36% / 0.72 | 825 / 37% / 0.66 | 1026 / 42% / 0.67 | 246 / 37% / 0.73 | 151 / 36% / 0.80 | 110 / 33% / 0.72 |
| GBP/USD | 228 / 38% / 0.86 | 164 / 34% / 0.84 | 92 / 46% / 1.08 | 210 / 37% / 0.81 | 625 / 38% / 0.70 | 39 / 53% / 1.42 | 423 / 33% / 0.65 | 849 / 35% / 0.64 | 1014 / 42% / 0.66 | 248 / 41% / 0.85 | 140 / 34% / 0.71 | 97 / 40% / 0.99 |
| USD/JPY | 176 / 39% / 0.83 | 121 / 36% / 0.85 | 101 / 39% / 0.84 | 173 / 40% / 0.88 | 518 / 38% / 0.75 | 32 / 31% / 0.63 | 307 / 33% / 0.68 | — | 1057 / 44% / 0.70 | 289 / 48% / 1.03 | 163 / 42% / 1.09 | 67 / 26% / 0.52 |
| USD/CAD | 216 / 39% / 0.81 | 143 / 36% / 0.84 | 101 / 38% / 0.79 | 212 / 39% / 0.81 | 601 / 38% / 0.68 | 44 / 29% / 0.54 | 459 / 36% / 0.69 | — | — | 233 / 36% / 0.66 | 153 / 38% / 0.77 | 87 / 36% / 0.85 |
| AUD/USD | 160 / 33% / 0.64 | 103 / 32% / 0.71 | 70 / 41% / 0.89 | 161 / 34% / 0.63 | 475 / 37% / 0.62 | 28 / 29% / 0.45 | 345 / 32% / 0.56 | — | 1023 / 37% / 0.52 | 267 / 38% / 0.58 | 124 / 38% / 0.82 | 77 / 36% / 0.80 |
| USD/CHF | 210 / 35% / 0.68 | 164 / 28% / 0.56 | 109 / 31% / 0.55 | 190 / 37% / 0.75 | 464 / 41% / 0.74 | 37 / 57% / 1.62 | 353 / 39% / 0.74 | 797 / 36% / 0.58 | 973 / 47% / 0.72 | 234 / 45% / 1.06 | 154 / 37% / 0.78 | 97 / 37% / 0.92 |
| NZD/USD | 148 / 39% / 0.80 | 113 / 37% / 0.82 | 69 / 34% / 0.62 | 146 / 38% / 0.79 | 410 / 37% / 0.55 | 30 / 46% / 0.76 | 291 / 32% / 0.48 | — | 1005 / 35% / 0.46 | 293 / 41% / 0.65 | 143 / 34% / 0.69 | 63 / 36% / 0.89 |
| EUR/GBP | 173 / 30% / 0.51 | 130 / 24% / 0.46 | 67 / 27% / 0.40 | 165 / 31% / 0.56 | 280 / 36% / 0.56 | 23 / 35% / 0.59 | 211 / 34% / 0.58 | — | — | 97 / 38% / 0.61 | 142 / 35% / 0.66 | 113 / 29% / 0.56 |
| EUR/JPY | 171 / 43% / 1.04 | 123 / 41% / 1.12 | 70 / 40% / 0.92 | 170 / 43% / 1.04 | 574 / 37% / 0.61 | 41 / 44% / 0.69 | 342 / 31% / 0.52 | 923 / 38% / 0.66 | — | 201 / 44% / 0.95 | 214 / 37% / 0.82 | 93 / 39% / 0.95 |
| GBP/JPY | 158 / 38% / 0.74 | 111 / 33% / 0.70 | 64 / 30% / 0.48 | 158 / 40% / 0.85 | 594 / 35% / 0.60 | 40 / 39% / 0.88 | 336 / 36% / 0.66 | 911 / 36% / 0.67 | — | 186 / 48% / 1.10 | 140 / 43% / 1.03 | 69 / 33% / 0.81 |
| AUD/JPY | 156 / 38% / 0.79 | 118 / 37% / 0.87 | 79 / 35% / 0.70 | 152 / 39% / 0.83 | 518 / 33% / 0.52 | 35 / 38% / 0.79 | 333 / 29% / 0.49 | — | — | 167 / 44% / 0.88 | 153 / 40% / 0.94 | 58 / 45% / 1.08 |
| CAD/JPY | 158 / 38% / 0.74 | 101 / 40% / 0.92 | 75 / 35% / 0.62 | 152 / 40% / 0.80 | 517 / 35% / 0.51 | 31 / 19% / 0.27 | 346 / 31% / 0.48 | — | 1033 / 42% / 0.63 | 156 / 34% / 0.65 | 169 / 46% / 1.18 | 69 / 36% / 0.87 |
| CHF/JPY | 187 / 37% / 0.74 | 130 / 34% / 0.77 | 93 / 33% / 0.66 | 182 / 39% / 0.83 | 554 / 36% / 0.53 | 44 / 34% / 0.72 | 351 / 33% / 0.52 | 853 / 37% / 0.62 | — | 117 / 37% / 0.50 | 142 / 28% / 0.45 | 100 / 40% / 1.01 |
| NZD/JPY | 152 / 43% / 0.92 | 100 / 38% / 0.91 | 86 / 44% / 0.91 | 144 / 43% / 0.93 | 467 / 39% / 0.55 | 35 / 31% / 0.53 | 300 / 36% / 0.54 | — | — | 127 / 31% / 0.55 | 141 / 43% / 0.94 | 54 / 30% / 0.54 |
| EUR/AUD | 142 / 39% / 0.82 | 103 / 38% / 0.87 | 76 / 36% / 0.67 | 130 / 40% / 0.81 | 616 / 44% / 0.76 | 32 / 35% / 0.55 | 367 / 42% / 0.80 | 845 / 38% / 0.60 | — | 121 / 52% / 1.23 | 145 / 42% / 0.97 | 89 / 37% / 0.81 |
| EUR/CAD | 208 / 40% / 0.85 | 141 / 37% / 0.89 | 97 / 45% / 1.04 | 195 / 39% / 0.83 | 608 / 33% / 0.51 | 35 / 25% / 0.43 | 451 / 31% / 0.51 | 761 / 37% / 0.58 | 1011 / 34% / 0.45 | 118 / 39% / 0.71 | 153 / 29% / 0.54 | 91 / 33% / 0.71 |
| EUR/CHF | 165 / 37% / 0.74 | 134 / 36% / 0.79 | 80 / 39% / 0.85 | 165 / 37% / 0.75 | 312 / 38% / 0.54 | 29 / 25% / 0.29 | 220 / 40% / 0.61 | — | — | 102 / 49% / 0.91 | 127 / 48% / 1.03 | 99 / 34% / 0.64 |
| GBP/AUD | 139 / 33% / 0.67 | 99 / 30% / 0.66 | 61 / 27% / 0.50 | 140 / 32% / 0.62 | 592 / 37% / 0.58 | 35 / 28% / 0.38 | 363 / 34% / 0.58 | 827 / 35% / 0.55 | — | 135 / 34% / 0.60 | 121 / 38% / 0.79 | 70 / 31% / 0.68 |
| GBP/CAD | 206 / 37% / 0.69 | 158 / 30% / 0.58 | 97 / 42% / 0.88 | 195 / 36% / 0.66 | 582 / 35% / 0.50 | 32 / 39% / 0.81 | 415 / 31% / 0.47 | 714 / 32% / 0.47 | 979 / 32% / 0.38 | 113 / 31% / 0.52 | 115 / 31% / 0.58 | 115 / 36% / 0.84 |
| GBP/CHF | 152 / 28% / 0.47 | 118 / 24% / 0.45 | 76 / 27% / 0.41 | 138 / 28% / 0.48 | 473 / 34% / 0.42 | 26 / 52% / 0.75 | 334 / 33% / 0.45 | — | — | 114 / 35% / 0.55 | 141 / 33% / 0.68 | 100 / 38% / 0.72 |
| AUD/NZD | 132 / 22% / 0.31 | 92 / 16% / 0.25 | 64 / 14% / 0.20 | 134 / 22% / 0.32 | 270 / 42% / 0.53 | 26 / 29% / 0.36 | 191 / 41% / 0.55 | — | — | 77 / 32% / 0.33 | 87 / 36% / 0.69 | 82 / 25% / 0.40 |
| AUD/CAD | 153 / 32% / 0.52 | 101 / 22% / 0.38 | 75 / 35% / 0.60 | 152 / 32% / 0.52 | 475 / 37% / 0.49 | 31 / 32% / 0.46 | 343 / 32% / 0.44 | — | 958 / 27% / 0.27 | 63 / 25% / 0.34 | 118 / 37% / 0.78 | 74 / 43% / 1.07 |

### 7.3 Per-module nightly validation
`data/validation_metrics.json`, regenerated nightly, holds the spec v2/v1 per-pair numbers (730-day H1 70/30 and 36-month
walk-forward) for all 27 legacy pair-modules, with a fifth gate, "pooled". All 27 are QUARANTINED.

### 7.4 Round 4: Candle Range Theory (pre-registered, 5 hypotheses; code `engine/v3_strategies.family_crt`)
Rules: `research/PREREGISTRATION_R4.md`. C2 sweeps C1's high/low and closes back inside C1's range; enter at C2's close
(CRT5: first M15 close beyond the prior 4 M15 bars within 2 h), stop = C2 extreme ± 0.1·ATR14(tf), target = nearest of
C1's opposite extreme and the §3.0 barrier set (R:R 1.0–2.0, unforced), stop cap 1.5·ATR14(tf), max hold 2 candles.
Development 2020-01 → 2025-11, 22 pairs, alpha 0.01:

| Variant | Trades | Raw WR | Decided WR | PF | Exp. (R) | G10 PF | Gate |
|---|---|---|---|---|---|---|---|
| CRT1 H4 | 15,810 | 31.9% | 35.9% | 0.57 | −0.283 | 0.65 | fail |
| CRT2 D1 | 934 | 34.6% | 37.6% | 0.65 | −0.192 | 0.82 | fail |
| CRT3 H1 | 25,540 | 31.8% | 35.0% | 0.48 | −0.389 | 0.56 | fail |
| CRT4 H4 deep sweep + rejection half | 0 | n/a | n/a | n/a | n/a | n/a | no valid trades (median 0.23R room to target) |
| CRT5 H4 + M15 confirmation | 5,469 | 33.9% | 37.0% | 0.58 | −0.259 | 0.60 | fail |

Gross edge before costs is −0.01R to −0.05R. Holdout remains sealed; 17 hypotheses tested so far, none passing.

## 8. Automation, file layout, frontend

**Workflows** (`.github/workflows/`; all commit JSON state to `/data` as `majorpulse-bot`, using concurrency group
`majorpulse-state`):

| Workflow | Schedule (UTC) | What it does |
|---|---|---|
| `hourly_scanner.yml` | `1 7-17 * * 1-5` | `python -m engine.run_scan` right after each H1 close |
| `signal_scanner.yml` | `*/15 0-21 * * 1-5` | same scan for M15 modules plus paper tracking |
| `nightly_validation.yml` | `40 22 * * 0-5` (timeout 150 min) | `python -m engine.run_validation`: 36 months of Dukascopy M15 for all 28 pairs (actions/cache), per-module gates, pooled quarantine, embeds `pooled_research` |
| `deploy_pages.yml` | on `web/` changes | Vite build → GitHub Pages; the site reads `/data` from `raw.githubusercontent.com` |
| `export_history.yml` | manual | pushes the cached 36-month M15 data to `history-dump` |
| `export_long_history.yml` | manual (input `start`, default 2019-01-01) | 28-job matrix, Dukascopy M15 per pair → `history-long` branch |

**Files:**
- `engine/config.py`: pairs, spreads, routing, thresholds, `POOLED_QUARANTINE`.
- `engine/data_fetcher.py`: feeds, cache, DXY, calendar.
- `engine/indicators.py`: indicators, levels, swings, look-ahead-safe HTF alignment.
- `engine/macro_filter.py`: strength matrices, DXY and cross gates.
- `engine/signal_engine.py`: Setup, features, barriers, resolvers, strategies A–D, `walk_trade`, news and portfolio rules.
- `engine/h1_strategies.py`: S1–S3.
- `engine/v3_strategies.py`: T, F and SE families.
- `engine/validator.py`: per-module gates, Monte Carlo, pooled quarantine.
- `engine/paper_tracker.py`: the ledger (PENDING → ACTIVE → TP_HIT / SL_HIT / BE_HIT / EXPIRED).
- `engine/run_scan.py`, `engine/run_validation.py`: workflow entry points.
- `research/`:
  - `PREREGISTRATION.md`, `round3.py` (pooled harness), `report_round3.py`.
  - `results/`: dev results JSON, trade log, report.
  - Older rounds: `candidates.py`, `run_research.py`.
- `scripts/`: `make_demo_data.py`, `export_long_history.py`.
- `tests/`: `test_pipeline.py` (offline end to end), `test_v3.py` (universe, resolver, fix-time DST, seasonality
  routing, unmitigated look-ahead, pooled quarantine, bootstrap).
- `data/`: `signals.json`, `validation_metrics.json`, `currency_strength.json`, `paper_ledger.json`, `status.json`,
  `news.json`, and `candles/<PAIR>.json` plus `<PAIR>_H1.json` for the 10 G10 pairs.

**Frontend** (`/web`: React + Vite + Tailwind + TradingView Lightweight Charts). Polls `/data` every 60 seconds and falls
back to a bundled seed labelled **DEMO**.
- **Signal board:**
  - Shows a "Scanning" radar when nothing is ACTIVE, stating that every module is quarantined by its own gates or by the
    pooled test.
  - Signal cards show entry, stop, target, R:R tier, barrier label, tags and validated stats.
- **Chart drawer:** M15/H1 candles with EMA20/50, Bollinger bands, Asian range and PDH/PDL.
- **Currency strength strip:** 28-pair rank-normalised matrix with sparklines; DXY bias.
- **Performance page:**
  - live paper KPIs (decided and raw WR, PF, expectancy, net R, outcomes);
  - equity curves (paper vs. active-module out-of-sample);
  - tier stats;
  - per-module audit table with five gates (walk-forward · MC · WR/PF · live · pooled) and reasons;
  - **"Pooled research · round 3" table** with every variant's trades, raw and decided WR, PF, expectancy, p-value,
    worst-year MC drawdown, G10 vs. crosses PF, gate checks and the result.

## 9. Known limitations and risks

- **The target is not reachable with the edges found.** A 60 % decided win rate at R:R ≥ 1:1 needs about +0.3R gross
  per trade after 1.5 × spread costs. The best documented intraday FX effect tested here is about +0.05R gross.
  Shrinking targets below 1:1 is ruled out by the spec, and rounds 1–2 showed it does not create profit anyway.
- **Regime dependence:** single-pair passes (D on EUR/JPY in 2024–26) reverse in other years. 730-day / 30 % out-of-sample
  windows (about 220 days) are short enough for luck to pass the gates; pooling and pre-registration exist to catch this.
- **Correlation between pairs:** the 22 pairs share 8 currencies. The bootstrap resamples whole days to account for
  this, and the exposure cap limits it live; the effective number of independent bets is far below the trade count.
- **Sample size:** pooled samples are large (750–11,000 trades), so the failures are not small-sample noise. Per-pair
  cells hold 30–1,000 trades, too few to trust individually.
- **Not modelled:** historical news blackout (no free calendar), swap/rollover, variable spreads at news or rollover
  (the fixed spread is optimistic there), and broker requotes.
- **Live feeds:** Yahoo intraday data covers 60 days; GitHub cron can start 5–15+ minutes late.
- **What is still missing:** any strategy that passes. Next steps that respect the rules:
  1. Pre-register a new round (new N, new α), develop on 2020–2025, and open the sealed holdout once.
  2. Look at structurally different cost regimes: H4/D1 holding periods where the spread is < 0.03R. Expect lower win
     rates there, so this route conflicts with the 60 % target.
  3. Or the owner revises the target, for example accepting PF ≥ 1.3 with a 45–55 % win rate, which is a business
     decision and is **not** made here.
