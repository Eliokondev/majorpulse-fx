# STRAND DESK AI — Validation Report

Generated 2026-12-02 21:15 UTC from commit `fabdde8eac` in 6.9s. Every number below comes from simulated trades on genuine stored market data, out of sample.

## Verdict

**No (family, tier) combination passed every gate.** Live output is `NO QUALIFIED TRADE — MARKET CONDITIONS DO NOT SATISFY REQUIRED EDGE` until one does. EXPERIMENTAL combinations are paper-tracked as SHADOW signals only.

## Data

- Decision interval: 1h. Instruments with usable history: 25.
- Window: 2024-12-03 → 2026-12-02 20:59 (crypto history is limited by Hyperliquid's 5000-candle window and grows run by run).
- Candidates generated: 32,609; resolved and contradiction-filtered per tier: 1:1 14,506, 1:1.5 14,505, 1:2 14,504.
- Costs (round trip): crypto 0.06%, FX 0.02%, gold 0.03%, indices 0.03%. Stress: costs ×1.5 and a 1-bar entry delay.

## Method

- Purged expanding walk-forward: first 40% of the timeline train-only, then 5 test windows. Training rows must exit 24 bars before a test window opens.
- Per tier: LightGBM fit → isotonic calibration and selection cut on the latest 25% of each training window (purged) → applied to the next test window.
- Intra-bar ambiguity (stop and target in one bar) = LOSS. Gaps through the stop exit at the open. Expiry after 24 bars at the close.
- Win rate counts expired trades as non-wins. Calibrated WR is the Beta(1,1)-Binomial posterior mean over the OOS trades.
- PRODUCTION needs: ≥100 OOS trades, calibrated WR inside the tier range, PF ≥ 1.25, DSR ≥ 0.95 (N = 21 trials), bootstrap P(E≤0) < 0.05, positive after 1.5× cost and after a 1-bar delay, half-life ≥ 15 min, Brier no worse than the base rate. Negative expectancy = RETIRED.

## Level B — out-of-sample results by tier (model-selected, non-overlapping)

| Tier | Target WR | OOS trades | Observed WR | Calibrated WR (90% CI) | PF | Expectancy | Max DD | MC DD p95 | Brier | Base Brier |
|---|---|---|---|---|---|---|---|---|---|---|
| 1:1 | 65%–72% | 123 | 42.3% | 42.4% (35.2%–49.7%) | 0.64 | -0.222R | 31.78R | 46.05R | 0.2906 | 0.2476 |
| 1:1.5 | 60%–66% | 764 | 38.7% | 38.8% (35.9%–41.7%) | 0.79 | -0.143R | 125.97R | 185.69R | 0.2461 | 0.2373 |
| 1:2 | 52%–60% | 2955 | 29.7% | 29.8% (28.4%–31.2%) | 0.79 | -0.159R | 476.07R | 600.23R | 0.2141 | 0.2093 |

Rule-only baseline (every contradiction-filtered trigger in the same test windows, no model, non-overlapping):

| Tier | Trades | WR | PF | Expectancy |
|---|---|---|---|---|
| 1:1 | 8382 | 49.3% | 0.79 | -0.121R |
| 1:1.5 | 8004 | 39.5% | 0.85 | -0.102R |
| 1:2 | 7743 | 31.8% | 0.86 | -0.102R |

## Strategy status by (family, tier)

| Family | Tier | Status | OOS trades | WR | Calibrated WR | PF | Expectancy | 1-bar delay @1.5× cost | Half-life | DSR | Boot P(E≤0) | Why not PRODUCTION |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F1 Trend Pullback | 1:1 | **RETIRED** | 41 | 31.7% | 32.6% | 0.43 | -0.407R | -0.366R | 0 min | 0.000 | 1.000 | net expectancy -0.407R <= 0 |
| F2 Breakout Momentum | 1:1 | **EXPERIMENTAL** | 15 | 60.0% | 58.8% | 1.08 | +0.039R | -0.178R | 9 min | 0.091 | 0.446 | only 15 OOS trades (< 100); calibrated WR 58.8% below 65%; PF 1.08 < 1.25; DSR 0.091 < 0.95; bootstrap P(E<=0) 0.446 >= 0.05; negative under 1-bar delay + 1.5x cost; negative at 1.5x cost; signal half-life < 15 min |
| F3 Squeeze Expansion | 1:1 | **RETIRED** | 6 | 50.0% | 50.0% | 0.68 | -0.203R | -0.538R | 0 min | 0.100 | 0.756 | net expectancy -0.203R <= 0 |
| F4 Range Mean Reversion | 1:1 | **EXPERIMENTAL** | 0 | — | 50.0% | — | — | — | 0 min | — | — | no out-of-sample trades |
| F5 Liquidity Sweep Reversal | 1:1 | **RETIRED** | 10 | 40.0% | 41.7% | 0.55 | -0.293R | -0.339R | 0 min | 0.026 | 0.918 | net expectancy -0.293R <= 0 |
| F6 Funding Contrarian | 1:1 | **RETIRED** | 5 | 40.0% | 42.9% | 0.59 | -0.263R | -0.175R | 0 min | 0.113 | 0.694 | net expectancy -0.263R <= 0 |
| F7 Cascade Exhaustion Fade | 1:1 | **EXPERIMENTAL** | 0 | — | 50.0% | — | — | — | 0 min | — | — | no out-of-sample trades |
| F8 Cross-Market Confluence | 1:1 | **RETIRED** | 46 | 45.7% | 45.8% | 0.78 | -0.124R | -0.293R | 0 min | 0.000 | 0.826 | net expectancy -0.124R <= 0 |
| F1 Trend Pullback | 1:1.5 | **RETIRED** | 190 | 36.3% | 36.5% | 0.76 | -0.164R | -0.212R | 0 min | 0.000 | 0.970 | net expectancy -0.164R <= 0 |
| F2 Breakout Momentum | 1:1.5 | **RETIRED** | 314 | 43.9% | 44.0% | 0.92 | -0.049R | -0.178R | 0 min | 0.000 | 0.712 | net expectancy -0.049R <= 0 |
| F3 Squeeze Expansion | 1:1.5 | **RETIRED** | 69 | 39.1% | 39.4% | 0.70 | -0.226R | -0.351R | 0 min | 0.000 | 0.950 | net expectancy -0.226R <= 0 |
| F4 Range Mean Reversion | 1:1.5 | **RETIRED** | 1 | 0.0% | 33.3% | 0.00 | -1.066R | -0.889R | 0 min | — | — | net expectancy -1.066R <= 0 |
| F5 Liquidity Sweep Reversal | 1:1.5 | **RETIRED** | 33 | 36.4% | 37.1% | 0.73 | -0.193R | -0.297R | 0 min | 0.001 | 0.896 | net expectancy -0.193R <= 0 |
| F6 Funding Contrarian | 1:1.5 | **RETIRED** | 17 | 17.6% | 21.1% | 0.30 | -0.582R | -0.399R | 0 min | 0.003 | 1.000 | net expectancy -0.582R <= 0 |
| F7 Cascade Exhaustion Fade | 1:1.5 | **EXPERIMENTAL** | 6 | 50.0% | 50.0% | 1.87 | +0.338R | +0.100R | 49 min | 0.390 | 0.000 | only 6 OOS trades (< 100); calibrated WR 50.0% below 60%; DSR 0.39 < 0.95; Brier worse than base rate |
| F8 Cross-Market Confluence | 1:1.5 | **RETIRED** | 134 | 32.8% | 33.1% | 0.67 | -0.234R | -0.319R | 0 min | 0.000 | 0.972 | net expectancy -0.234R <= 0 |
| F1 Trend Pullback | 1:2 | **RETIRED** | 712 | 25.1% | 25.2% | 0.66 | -0.257R | -0.268R | 0 min | 0.000 | 1.000 | net expectancy -0.257R <= 0 |
| F2 Breakout Momentum | 1:2 | **RETIRED** | 1011 | 33.3% | 33.4% | 0.85 | -0.112R | -0.197R | 0 min | 0.000 | 0.984 | net expectancy -0.112R <= 0 |
| F3 Squeeze Expansion | 1:2 | **RETIRED** | 282 | 34.4% | 34.5% | 0.88 | -0.085R | -0.206R | 0 min | 0.000 | 0.768 | net expectancy -0.085R <= 0 |
| F4 Range Mean Reversion | 1:2 | **EXPERIMENTAL** | 7 | 57.1% | 55.6% | 2.25 | +0.579R | +0.401R | 177 min | 0.478 | 0.072 | only 7 OOS trades (< 100); DSR 0.478 < 0.95; bootstrap P(E<=0) 0.072 >= 0.05; Brier worse than base rate |
| F5 Liquidity Sweep Reversal | 1:2 | **RETIRED** | 130 | 33.8% | 34.1% | 0.97 | -0.022R | -0.155R | 0 min | 0.000 | 0.598 | net expectancy -0.022R <= 0 |
| F6 Funding Contrarian | 1:2 | **EXPERIMENTAL** | 59 | 35.6% | 36.1% | 1.11 | +0.068R | +0.005R | 136 min | 0.004 | 0.358 | only 59 OOS trades (< 100); calibrated WR 36.1% below 52%; PF 1.11 < 1.25; DSR 0.004 < 0.95; bootstrap P(E<=0) 0.358 >= 0.05; Brier worse than base rate |
| F7 Cascade Exhaustion Fade | 1:2 | **RETIRED** | 63 | 20.6% | 21.5% | 0.76 | -0.160R | -0.156R | 0 min | 0.000 | 0.830 | net expectancy -0.160R <= 0 |
| F8 Cross-Market Confluence | 1:2 | **RETIRED** | 691 | 26.6% | 26.7% | 0.72 | -0.209R | -0.226R | 0 min | 0.000 | 1.000 | net expectancy -0.209R <= 0 |

## Walk-forward folds

| Tier | Fold | Test window (UTC) | Fit | Cal | Test | Cut | Selected |
|---|---|---|---|---|---|---|---|
| 1:1 | 0 | 2025-09-28 → 2025-12-23 | 2622 | 881 | 1154 | 1.010 | 0 |
| 1:1 | 1 | 2025-12-23 → 2026-03-19 | 3459 | 1164 | 1075 | 1.010 | 0 |
| 1:1 | 2 | 2026-03-19 → 2026-06-13 | 4272 | 1437 | 1893 | 1.010 | 0 |
| 1:1 | 3 | 2026-06-13 → 2026-09-07 | 5710 | 1906 | 3396 | 0.590 | 134 |
| 1:1 | 4 | 2026-09-07 → 2026-12-02 | 8226 | 2752 | 3454 | 1.010 | 0 |
| 1:1.5 | 0 | 2025-09-28 → 2025-12-23 | 2622 | 881 | 1154 | 0.468 | 247 |
| 1:1.5 | 1 | 2025-12-23 → 2026-03-19 | 3457 | 1166 | 1075 | 0.440 | 88 |
| 1:1.5 | 2 | 2026-03-19 → 2026-06-13 | 4268 | 1437 | 1893 | 1.010 | 0 |
| 1:1.5 | 3 | 2026-06-13 → 2026-09-07 | 5709 | 1906 | 3396 | 0.438 | 558 |
| 1:1.5 | 4 | 2026-09-07 → 2026-12-02 | 8222 | 2750 | 3453 | 1.010 | 0 |
| 1:2 | 0 | 2025-09-28 → 2025-12-23 | 2621 | 881 | 1154 | 0.419 | 168 |
| 1:2 | 1 | 2025-12-23 → 2026-03-19 | 3456 | 1164 | 1075 | 0.472 | 84 |
| 1:2 | 2 | 2026-03-19 → 2026-06-13 | 4265 | 1437 | 1893 | 0.392 | 315 |
| 1:2 | 3 | 2026-06-13 → 2026-09-07 | 5707 | 1906 | 3396 | 0.353 | 2982 |
| 1:2 | 4 | 2026-09-07 → 2026-12-02 | 8217 | 2752 | 3452 | 0.338 | 330 |

## Honest limits

- Order-book (E2 L2) and open-interest (E4) engines have no public history; they are live telemetry only and play no part in any decision.
- Yahoo 1h history covers the last 730 days; Hyperliquid serves the last 5000 candles per interval. Indices have no holiday calendar.
- These are backtests. Level C (the live SHA-256 ledger) is the only prospective evidence.
