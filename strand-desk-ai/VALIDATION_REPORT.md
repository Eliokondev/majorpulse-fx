# STRAND DESK AI — Validation Report

Generated 2026-12-02 21:01 UTC from commit `aad5d8a07f` in 9.5s. Every number below comes from simulated trades on genuine stored market data, out of sample.

## Verdict

**No (family, tier) combination passed every gate.** Live output is `NO QUALIFIED TRADE — MARKET CONDITIONS DO NOT SATISFY REQUIRED EDGE` until one does. EXPERIMENTAL combinations are paper-tracked as SHADOW signals only.

## Data

- Decision interval: 1h. Instruments with usable history: 25.
- Window: 2024-12-03 → 2026-12-02 20:29 (crypto history is limited by Hyperliquid's 5000-candle window and grows run by run).
- Candidates generated: 32,473; resolved and contradiction-filtered per tier: 1:1 14,498, 1:1.5 14,497, 1:2 14,496.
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
| 1:1 | 65%–72% | 121 | 43.0% | 43.1% (35.8%–50.5%) | 0.66 | -0.208R | 29.67R | 42.81R | 0.2872 | 0.2478 |
| 1:1.5 | 60%–66% | 489 | 40.1% | 40.1% (36.5%–43.8%) | 0.82 | -0.122R | 80.33R | 113.10R | 0.2509 | 0.2403 |
| 1:2 | 52%–60% | 2676 | 29.7% | 29.7% (28.2%–31.1%) | 0.77 | -0.172R | 461.58R | 606.16R | 0.2137 | 0.2090 |

Rule-only baseline (every contradiction-filtered trigger in the same test windows, no model, non-overlapping):

| Tier | Trades | WR | PF | Expectancy |
|---|---|---|---|---|
| 1:1 | 8374 | 49.3% | 0.79 | -0.120R |
| 1:1.5 | 7996 | 39.6% | 0.85 | -0.101R |
| 1:2 | 7735 | 31.8% | 0.86 | -0.102R |

## Strategy status by (family, tier)

| Family | Tier | Status | OOS trades | WR | Calibrated WR | PF | Expectancy | 1-bar delay @1.5× cost | Half-life | DSR | Boot P(E≤0) | Why not PRODUCTION |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F1 Trend Pullback | 1:1 | **RETIRED** | 41 | 31.7% | 32.6% | 0.43 | -0.407R | -0.366R | 0 min | 0.000 | 1.000 | net expectancy -0.407R <= 0 |
| F2 Breakout Momentum | 1:1 | **EXPERIMENTAL** | 15 | 60.0% | 58.8% | 1.08 | +0.039R | -0.178R | 9 min | 0.122 | 0.446 | only 15 OOS trades (< 100); calibrated WR 58.8% below 65%; PF 1.08 < 1.25; DSR 0.122 < 0.95; bootstrap P(E<=0) 0.446 >= 0.05; negative under 1-bar delay + 1.5x cost; negative at 1.5x cost; signal half-life < 15 min |
| F3 Squeeze Expansion | 1:1 | **RETIRED** | 6 | 50.0% | 50.0% | 0.68 | -0.203R | -0.538R | 0 min | 0.119 | 0.756 | net expectancy -0.203R <= 0 |
| F4 Range Mean Reversion | 1:1 | **EXPERIMENTAL** | 0 | — | 50.0% | — | — | — | 0 min | — | — | no out-of-sample trades |
| F5 Liquidity Sweep Reversal | 1:1 | **RETIRED** | 9 | 44.4% | 45.5% | 0.65 | -0.208R | -0.336R | 0 min | 0.064 | 0.794 | net expectancy -0.208R <= 0 |
| F6 Funding Contrarian | 1:1 | **RETIRED** | 4 | 50.0% | 50.0% | 0.88 | -0.066R | -0.030R | 0 min | 0.240 | — | net expectancy -0.066R <= 0 |
| F7 Cascade Exhaustion Fade | 1:1 | **EXPERIMENTAL** | 0 | — | 50.0% | — | — | — | 0 min | — | — | no out-of-sample trades |
| F8 Cross-Market Confluence | 1:1 | **RETIRED** | 46 | 45.7% | 45.8% | 0.78 | -0.124R | -0.293R | 0 min | 0.001 | 0.826 | net expectancy -0.124R <= 0 |
| F1 Trend Pullback | 1:1.5 | **RETIRED** | 125 | 34.4% | 34.6% | 0.67 | -0.233R | -0.302R | 0 min | 0.000 | 0.992 | net expectancy -0.233R <= 0 |
| F2 Breakout Momentum | 1:1.5 | **RETIRED** | 218 | 46.3% | 46.4% | 1.00 | -0.000R | -0.148R | 0 min | 0.000 | 0.490 | net expectancy -0.000R <= 0 |
| F3 Squeeze Expansion | 1:1.5 | **RETIRED** | 50 | 42.0% | 42.3% | 0.82 | -0.120R | -0.272R | 0 min | 0.001 | 0.680 | net expectancy -0.120R <= 0 |
| F4 Range Mean Reversion | 1:1.5 | **RETIRED** | 1 | 0.0% | 33.3% | 0.00 | -1.066R | -0.889R | 0 min | — | — | net expectancy -1.066R <= 0 |
| F5 Liquidity Sweep Reversal | 1:1.5 | **RETIRED** | 18 | 33.3% | 35.0% | 0.62 | -0.283R | -0.421R | 0 min | 0.013 | 0.952 | net expectancy -0.283R <= 0 |
| F6 Funding Contrarian | 1:1.5 | **RETIRED** | 5 | 20.0% | 28.6% | 0.33 | -0.574R | -0.184R | 0 min | 0.105 | 1.000 | net expectancy -0.574R <= 0 |
| F7 Cascade Exhaustion Fade | 1:1.5 | **EXPERIMENTAL** | 3 | 33.3% | 40.0% | 1.15 | +0.061R | -0.207R | 8 min | 0.333 | — | only 3 OOS trades (< 100); calibrated WR 40.0% below 60%; PF 1.15 < 1.25; DSR 0.333 < 0.95; bootstrap P(E<=0) None >= 0.05; negative under 1-bar delay + 1.5x cost; signal half-life < 15 min; Brier worse than base rate |
| F8 Cross-Market Confluence | 1:1.5 | **RETIRED** | 69 | 33.3% | 33.8% | 0.68 | -0.226R | -0.302R | 0 min | 0.000 | 0.974 | net expectancy -0.226R <= 0 |
| F1 Trend Pullback | 1:2 | **RETIRED** | 639 | 25.7% | 25.7% | 0.67 | -0.258R | -0.272R | 0 min | 0.000 | 1.000 | net expectancy -0.258R <= 0 |
| F2 Breakout Momentum | 1:2 | **RETIRED** | 936 | 32.8% | 32.8% | 0.83 | -0.130R | -0.221R | 0 min | 0.000 | 0.996 | net expectancy -0.130R <= 0 |
| F3 Squeeze Expansion | 1:2 | **RETIRED** | 264 | 34.1% | 34.2% | 0.87 | -0.097R | -0.217R | 0 min | 0.000 | 0.822 | net expectancy -0.097R <= 0 |
| F4 Range Mean Reversion | 1:2 | **EXPERIMENTAL** | 7 | 57.1% | 55.6% | 2.25 | +0.579R | +0.401R | 177 min | 0.519 | 0.072 | only 7 OOS trades (< 100); DSR 0.519 < 0.95; bootstrap P(E<=0) 0.072 >= 0.05; Brier worse than base rate |
| F5 Liquidity Sweep Reversal | 1:2 | **EXPERIMENTAL** | 114 | 36.0% | 36.2% | 1.05 | +0.032R | -0.120R | 10 min | 0.000 | 0.432 | calibrated WR 36.2% below 52%; PF 1.05 < 1.25; DSR 0.0 < 0.95; bootstrap P(E<=0) 0.432 >= 0.05; negative under 1-bar delay + 1.5x cost; negative at 1.5x cost; signal half-life < 15 min; Brier worse than base rate |
| F6 Funding Contrarian | 1:2 | **EXPERIMENTAL** | 52 | 36.5% | 37.0% | 1.18 | +0.109R | +0.032R | 158 min | 0.023 | 0.326 | only 52 OOS trades (< 100); calibrated WR 37.0% below 52%; PF 1.18 < 1.25; DSR 0.023 < 0.95; bootstrap P(E<=0) 0.326 >= 0.05; Brier worse than base rate |
| F7 Cascade Exhaustion Fade | 1:2 | **RETIRED** | 59 | 20.3% | 21.3% | 0.77 | -0.150R | -0.156R | 0 min | 0.000 | 0.842 | net expectancy -0.150R <= 0 |
| F8 Cross-Market Confluence | 1:2 | **RETIRED** | 605 | 26.0% | 26.0% | 0.67 | -0.253R | -0.273R | 0 min | 0.000 | 1.000 | net expectancy -0.253R <= 0 |

## Walk-forward folds

| Tier | Fold | Test window (UTC) | Fit | Cal | Test | Cut | Selected |
|---|---|---|---|---|---|---|---|
| 1:1 | 0 | 2025-09-28 → 2025-12-23 | 2622 | 881 | 1154 | 1.010 | 0 |
| 1:1 | 1 | 2025-12-23 → 2026-03-19 | 3459 | 1164 | 1075 | 1.010 | 0 |
| 1:1 | 2 | 2026-03-19 → 2026-06-13 | 4272 | 1437 | 1891 | 1.010 | 0 |
| 1:1 | 3 | 2026-06-13 → 2026-09-07 | 5710 | 1905 | 3392 | 0.590 | 132 |
| 1:1 | 4 | 2026-09-07 → 2026-12-02 | 8222 | 2750 | 3452 | 1.010 | 0 |
| 1:1.5 | 0 | 2025-09-28 → 2025-12-23 | 2622 | 881 | 1154 | 0.468 | 247 |
| 1:1.5 | 1 | 2025-12-23 → 2026-03-19 | 3457 | 1166 | 1075 | 0.440 | 88 |
| 1:1.5 | 2 | 2026-03-19 → 2026-06-13 | 4268 | 1437 | 1891 | 1.010 | 0 |
| 1:1.5 | 3 | 2026-06-13 → 2026-09-07 | 5709 | 1905 | 3392 | 0.445 | 230 |
| 1:1.5 | 4 | 2026-09-07 → 2026-12-02 | 8218 | 2751 | 3451 | 1.010 | 0 |
| 1:2 | 0 | 2025-09-28 → 2025-12-23 | 2621 | 881 | 1154 | 0.419 | 168 |
| 1:2 | 1 | 2025-12-23 → 2026-03-19 | 3456 | 1164 | 1075 | 0.472 | 84 |
| 1:2 | 2 | 2026-03-19 → 2026-06-13 | 4265 | 1437 | 1891 | 0.392 | 314 |
| 1:2 | 3 | 2026-06-13 → 2026-09-07 | 5707 | 1905 | 3392 | 0.353 | 2978 |
| 1:2 | 4 | 2026-09-07 → 2026-12-02 | 8213 | 2750 | 3450 | 1.010 | 0 |

## Honest limits

- Order-book (E2 L2) and open-interest (E4) engines have no public history; they are live telemetry only and play no part in any decision.
- Yahoo 1h history covers the last 730 days; Hyperliquid serves the last 5000 candles per interval. Indices have no holiday calendar.
- These are backtests. Level C (the live SHA-256 ledger) is the only prospective evidence.
