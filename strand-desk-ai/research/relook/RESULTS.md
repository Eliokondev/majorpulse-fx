# Strand Desk relook: results (31 Dec 2026)

**0 of 4 hypotheses passed all development gates. The holdout (2025-12 to 2026-12) was not opened. Nothing is live.**

## Diagnosis of F1-F8
- Rules: gross -0.035R / -0.020R / -0.018R at 1:1 / 1:1.5 / 1:2, before about 0.107R of costs (FX 0.155R).
- LightGBM layer: pooled out-of-sample AUC 0.487 / 0.483 / 0.493. Selected trades did worse than the unfiltered rules.
- Design fault: crypto history starts in May 2026, so fold 2 tested crypto with none in training (12% in fold 3).
- Stop-first rule: 0.5-1.1% of trades are ambiguous; splitting them evenly adds about 0.01R. Not the cause.

## Development, 2000-01 to 2025-11, net of costs and financing
| | Sharpe | Boot p | Post-publication Sharpe | 2x cost/yr | Alpha t | Win rate | PF | Failed gate |
|---|---|---|---|---|---|---|---|---|
| H1 trend, long/short | 0.43 | 0.016 | 0.42 | +1.7% | 1.40 | 33.6% | 1.80 | Sharpe, p, alpha |
| H2 trend, long/flat | 0.60 | 0.001 | 0.88 | +2.6% | 1.04 | 40.0% | 3.25 | alpha |
| H3 index pullback | 0.477 | 0.003 | 0.63 | +1.7% | 2.23 | 68.9% | 1.46 | Sharpe (needs 0.50) |
| H4 turn of month | 0.31 | 0.047 | 0.299 | +2.3% | 0.99 | 55.7% | 1.28 | Sharpe, p, post-publication, alpha |

H1/H2 win rate and PF are per holding episode before costs. H2 is flattered by a crypto list chosen in 2026.

## H3 notes
957 trades on 603 distinct entry dates (the five ETFs overlap), about 37 a year. Average win +0.34R, average loss -0.49R, average
trade about +0.08R (R = the 3 ATR stop); 10% stopped. 10 of 26 calendar years lost money. An independent re-implementation gave
the same 957 entries. All 12 neighbouring RSI/exit settings had PF 1.16-1.62 (post-hoc, not used for selection).
It meets a 65-72% win rate, but not at 1:1 reward to risk, so it does not satisfy the directive's 1:1 tier.
