# Strand Desk relook: pre-registration (31 Dec 2026)

Committed before any daily history below was fetched. Four hypotheses, one parameter set each, no variants.

## Why these
The 1h families F1-F8 have gross edge of about -0.02R to -0.03R before costs and pay about 0.11R in costs. The
LightGBM layer has out-of-sample AUC 0.49. So the next test uses slower effects that are documented in the
literature and where cost is small against the move. The author knows the published results; this is not a blind
discovery, so the post-publication period is gated separately.

## Data
Yahoo daily bars. Indices through ETFs with real opens and dividends (SPY, QQQ, DIA, EWG, EWU), gold GLD, seven FX
majors, twelve crypto (USD pairs), T-bill ^IRX. Weekday calendar; weekend crypto moves fall into Monday.
- Development: 2000-01-01 (or inception) to 2025-11-30.
- Holdout: 2025-12-01 to 2026-12-30, stored in a separate file, opened only for a hypothesis that passes development.
- Known contamination: the first Strand Desk audit already used 1h Yahoo data from the holdout dates for F1-F8.
  None of the four rules below was run on it.
- Known biases: the crypto list was chosen in 2026 (survivorship, flatters crypto longs). FX swap/carry is not modelled.

## Costs and financing (applied to every result)
One-way cost per unit traded: ETF 1.5 bp, gold 1.5 bp, FX 1 bp, crypto 5 bp. Longs in ETFs and gold pay the T-bill
rate. Crypto longs pay 10% a year funding; crypto shorts receive nothing.

## Hypotheses
- H1 TSMOM: position = mean of sign(return over 21, 63, 252 days), long/short, all instruments.
- H2 Trend, long or flat: same signal floored at 0, ETFs + gold + crypto only.
  H1 and H2 sizing: each instrument scaled to 10% annual volatility (60-day EWMA, cap 2x), equal weight inside a
  class, equal weight across available classes. Rebalanced on Friday's close signal, executed at the next close.
- H3 Index pullback: ETF close > SMA200 and RSI(2) < 10 -> buy next open. Exit next open after close > SMA5, or after
  10 days, or at a hard stop 3 x ATR(14) below entry (gap = open). 1/5 of capital per ETF.
- H4 Turn of month: long the five ETFs from the close of the second-last trading day to the close of the third
  trading day of the next month. Equal weight.

## Development gates (all required)
1. Net annualised Sharpe >= 0.5.
2. Stationary block bootstrap (21-day blocks, 5,000 draws) one-sided p < 0.0125 (0.05 / 4).
3. Net Sharpe >= 0.3 after publication: H1, H2 from 2012-06; H3, H4 from 2009-01.
4. Net return still positive at double costs.
5. Alpha against passively holding the same instruments (same sizing for H1/H2, equal weight for H3/H4):
   Newey-West t > 2.
Holdout gate: net return > 0. One year cannot prove an edge; it can only fail one.

The directive's win-rate ranges are reported for each hypothesis but are not used here. Changing the live gates is the
owner's decision. Nothing from this study is published live.

## Addendum, before any result was computed
Quality checks on the development file found two faults in Yahoo FX bars. Both are fixed in `study.clean()`:
summer bars dated one day early are moved forward, and one-day spikes over 4% that reverse to within 2% are dropped.
