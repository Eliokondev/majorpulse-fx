# Research round 4: Candle Range Theory (CRT), pre-registered 2 Dec 2026, before any CRT result exists

Same data, universe (22 tradeable pairs), costs, splits and shared mechanics as `PREREGISTRATION.md` (round 3).
Holdout 2025-12-01 → latest is still sealed and is opened once, only for variants that pass development.
Hypotheses this round: **5** → Bonferroni alpha = 0.05 / 5 = 0.01. (Cumulative across rounds 3+4: 17 hypotheses
→ 0.0029; a variant must also reach p < 0.0029 to be called ACTIVE.)

## CRT definition (fixed)
Candle 1 (C1) = the previous completed candle on the CRT timeframe; Candle 2 (C2) = the candle just completed.
Both must be consecutive candles (no gap).
- **Sell setup:** C2.high > C1.high (sweeps C1's high) **and** C2.close < C1.high **and** C2.close > C1.low.
- **Buy setup:** C2.low < C1.low **and** C2.close > C1.low **and** C2.close < C1.high.
- C2 sweeping both sides, or closing outside C1's range → no trade.
- Candle 3 is the trade: entry at C2's close (market, half-spread slippage), expected delivery to C1's opposite extreme.
- **Stop:** C2's extreme (high for sells, low for buys) ± 0.1 × ATR14(CRT timeframe).
- **Barrier / target:** nearest of {C1's opposite extreme, the round-3 structural barrier set}; runway rule
  (target = min(2.0, 0.92 × available R), reject below 1.0). Never forced.
- Reject: stop < 6 pips or > 1.5 × ATR14(CRT timeframe).
- Trade management: breakeven at +1R for targets ≥ 1.5R; close at market after 2 CRT-timeframe candles
  (H1: 6 h, H4: 12 h, D1: 48 h).
- H4 candles are UTC-aligned (00, 04, 08, 12, 16, 20); D1 = UTC day. Signals only 00:00–20:00 UTC on weekdays.

## Variants
| ID | CRT timeframe | Extra rule |
|---|---|---|
| CRT1 | H4 | base |
| CRT2 | D1 | base |
| CRT3 | H1 | base |
| CRT4 | H4 | sweep depth ≥ 0.15 × ATR14(H4) **and** C2 closes in the half of C1's range opposite the sweep |
| CRT5 | H4 | lower-timeframe confirmation: after C2 closes, the first M15 bar within the next 8 bars (2 h) that closes beyond the high (sell: below the low) of the previous 4 M15 bars triggers entry at its close; stop as above |

## Gate (unchanged from round 3)
Development (2020-01 → 2025-11, pooled 22 pairs): ≥ 200 trades, decided WR ≥ 60 %, PF ≥ 1.35, day-clustered
bootstrap p < 0.01 (and < 0.0029 to go ACTIVE). Holdout (once): ≥ 30 trades, decided WR ≥ 60 %, PF ≥ 1.35,
expectancy > 0, MC p95 drawdown ≤ 8.5 %.

Nothing above may change after results are seen.
