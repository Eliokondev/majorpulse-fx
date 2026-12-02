# Round 7 report: SMC liquidity / FVG models (exploratory)

Run 2 Dec 2026 on branch `research/round7-smc`. Plan: `research/EXPLORATORY_R7.md`
(committed before any data was read). Window: 2020-01-01 → 2025-11-30 (development only).
**The 2025-12 → now holdout was not loaded and is still sealed.**

## Bottom line

**0 of 370 cells pass Gate A (spec, 1:3) and 0 pass Gate B (55% WR at 1.5–2R).**
Before costs, every model family is close to breakeven (−0.08R to +0.10R per trade).
Spread costs of 0.06–0.39R per trade then make almost every cell negative. Nothing is
cleared for publication; `SMC_APPROVED_CELLS` in `engine/smc_signals.py` stays empty.

| | Phase 1 | Phase 2 |
|---|---|---|
| Data | 15M FX (history-long) | 15M / 5M (2020→) / 1M (2023→), FX + XAUUSD + US500 + NAS100 |
| Symbols | 5 FX | 8 |
| Cells | 130 | 370 |
| Gate A / Gate B passes | 0 / 0 | 0 / 0 |
| Cells with positive net expectancy | 2 | 9 |
| Lowest bootstrap p (Bonferroni α) | 0.37 (0.00038) | 0.10 (0.00014) |

## Gross edge vs costs (phase 2, mean over cells)

| Model | Entry TF | Net exp (R) | Gross exp (R) | Spread cost (R) | Decided WR |
|---|---|---|---|---|---|
| M1 4H FVG + LTF FVG | 15M | −0.04 | +0.10 | 0.14 | 33% |
| | 5M | −0.18 | +0.03 | 0.21 | 29% |
| | 1M | −0.33 | −0.04 | 0.29 | 24% |
| M2 Bias–Sweep–Entry | 15M | −0.22 | +0.01 | 0.23 | 24% |
| | 5M | −0.35 | −0.04 | 0.32 | 21% |
| | 1M | −0.47 | −0.08 | 0.39 | 18% |
| M3 15M trend + sweep + refine | 15M | −0.17 | 0.00 | 0.17 | 26% |
| | 5M | −0.24 | 0.00 | 0.24 | 24% |
| | 1M | −0.32 | −0.01 | 0.31 | 21% |
| M4 4H trend + 0.705 OTE | 4H/15M | −0.09 | −0.03 | 0.06 | 25% |

Lower entry timeframes mean tighter stops, so the fixed spread becomes a larger share of
each R. 1M entries are the worst on every model. On 1M EURUSD the median bar range
(1.1 pips) is below the spread (1.5 pips).

## Best cells (none is evidence of an edge)

- **Best full period:** M1 `extreme`, 15M, 3R with breakeven at +2R, killzones on, no SMT.
  454 trades, PF 1.16, +0.10R, decided WR 27.9%, p = 0.11. The edge sits in 2020–2023;
  the pseudo-OOS segment (2024–2025-11, 136 trades) is −0.06R. By year: 2022 +0.52R,
  2024 +0.24R, 2025 −0.32R.
- **Best pseudo-OOS:** M4, fixed 3R, no SMT. 234 OOS trades, +0.10R, PF 1.13, but
  −0.06R over the full period and a 54% max drawdown at 1% risk.
- **Gate B:** the highest decided WR at 1.5R with ≥ 200 trades is 42.3%, far below 55%.

## Ablations (phase 2, mean net expectancy across cells)

- **TP mode:** fixed 3R −0.27, fixed 2R −0.27, fixed 1.5R −0.28, opposing liquidity −0.28,
  3R with BE at 2R −0.26. The exit rule changes almost nothing, because the entries carry no edge.
- **Killzone filter:** on −0.23, off −0.32. Most of the gain is lower spread cost in
  London/NY.
- **SMT/DXY overlay:** on −0.27, off −0.27. No measurable effect.
- **Walk-forward efficiency** (24m select / 6m test): M1 15M 0.11 (IS +0.25R → OOS +0.03R).
  M4 1.27, but on tiny numbers (IS +0.05R → OOS +0.07R). M2 and M3 are negative in-sample.

## One observation to handle with care

US500 is the only symbol that is positive in both the best M1 cell (+0.40R, 57 trades)
and M4 fixed 3R (+0.29R, 83 trades). It was found after searching 370 cells × 8 symbols,
so it is a hypothesis, not a result. If it is pursued, it needs its own pre-registration
and the one-time holdout test.

## What was built (reusable whatever the verdict)

- `research/smc/`: deterministic primitives (FVG with the 75% rule and freshness, fractal
  pivots, liquidity pools, sweeps with `sweep_extreme`, displacement, OB, 0.705 OTE,
  regression trend, NY sessions/killzones), models M1–M4 + SMT/DXY overlay,
  event-driven simulator, matrix runner.
- `engine/smc_signals.py` + `engine/schemas/`: spec-section-5 JSON payloads, a JSON
  schema and Postgres/Supabase DDL. Gated by `SMC_APPROVED_CELLS` (empty).
- `.github/workflows/export_smc_history.yml` → `history-smc` branch: Dukascopy 5M
  (2020→) and 1M (2023→) for the 8 spec symbols, NZDUSD and DOLLAR.IDX. No gaps.

## Checks done

- Simulator vs an independent slow re-implementation: 900 setup × TP-mode cases, 0 mismatches.
- Look-ahead: 80 sampled setups (5 model variants, EURUSD and GBPJPY) re-detected with the
  data cut at the trigger bar give identical entry/SL/direction.
- Unit tests: `tests/test_smc_round7.py` (9 tests).
- Holdout guard: the loader drops everything from 2025-12-01 and asserts it.

## Limitations

- No historical news calendar, so only NFP is blocked (first Friday, 08:15–08:45 NY).
- Costs are standard-account round-trip spreads (commission-inclusive), × 1.5 in Asia,
  × 2 off-session, plus stop slippage. ECN pricing would cut costs by perhaps a third,
  which is still not enough to rescue a gross edge near zero.
- 1M cells cover 2023-01 → 2025-11 only, so their "IS" segment is 2023.
- Max drawdown compounds pooled trades in exit order at 1% risk each, so overlapping
  trades are treated as sequential.
- Phase 1 used a synthetic 5-leg DXY. Phase 2 uses Dukascopy DOLLAR.IDX.
