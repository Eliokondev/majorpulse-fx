# Round 7: SMC liquidity / FVG models (EXPLORATORY)

Committed on 2 Dec 2026, before any round-7 code reads price data.

## Status of this round

- **Exploratory, by owner decision (2 Dec 2026).** The full ablation matrix runs on the
  development window only (2020-01-01 → 2025-11-30). Many variants are compared, so no
  result here counts as validation. Any survivor needs its own pre-registration and the
  one-time holdout test (2025-12-01 → now). That holdout stays **sealed**: the loader
  cuts all data at 2025-11-30 23:59 UTC and asserts it.
- Source spec: "SMC Liquidity & 4H/LTF FVG Quantitative Backtester & Signal Engine"
  (master prompt supplied by the owner, 2 Dec 2026).
- Both target sets are reported (owner decision):
  - **Gate A (spec):** ≥200 trades in the pseudo-OOS segment, expectancy > +0.25R,
    decided WR ≥ 38%, PF ≥ 1.35 after costs, max DD < 8% at 1% risk, walk-forward
    efficiency ≥ 70%.
  - **Gate B (owner target, 2 Dec):** fixed R:R 1.5 or 2.0 only, ≥200 trades,
    decided WR ≥ 55%, PF ≥ 1.35.
- "Pseudo-OOS" = 2024-01-01 → 2025-11-30; "IS" = 2020-01-01 → 2023-12-31. Both are
  development data that earlier rounds have already searched, so they are a screen only.

## Universe and data

Spec symbols: EURUSD, GBPUSD, USDJPY, GBPJPY, AUDUSD, XAUUSD, US500, NAS100.
NZDUSD, USDCAD, USDCHF are loaded for the SMT/DXY overlay only.

- Phase 1 (now): FX only, 15M Dukascopy bid candles from `history-long`.
  4H and daily bars are built from 15M. Entry TF = 15M.
- Phase 2 (after `export_smc_history.yml` runs): 5M for all spec symbols from 2020,
  1M from 2023-01-01, plus XAUUSD, US500 (USA500.IDX), NAS100 (USATECH.IDX) and
  Dukascopy's DOLLAR.IDX. 1M-entry variants are only comparable on 2023-01 → 2025-11.

## Fixed definitions (no discretion)

Time: all session logic in `America/New_York`. 4H bars start at 17:00, 21:00, 01:00,
05:00, 09:00, 13:00 NY; daily bars at 17:00 NY. An HTF bar becomes visible only at its
close (open + 4h / + 1d).

- **FVG.** Bullish at bar i: high[i-2] < low[i]; zone [high[i-2], low[i]].
  Bearish: low[i-2] > high[i]; zone [high[i], low[i-2]]. If bar i+1's wick fills more
  than 75% of the gap the FVG is invalid. It becomes usable at the close of i+1.
  Mitigation (loss of freshness) = any wick entering the zone from bar i+2 on.
  Selection in a leg: highest bearish / lowest bullish unmitigated FVG.
- **Swings.** Fractal pivots, N = 2 bars each side on 1M/5M/15M, N = 3 on 4H/daily,
  confirmed only after N right-hand bars close.
- **Equal highs/lows.** Two confirmed pivots within 0.1 × ATR14 of each other form one pool.
- **Liquidity sweep.** Bearish: high[j] > L (an unswept confirmed pivot high from the
  last 24 h, or the Asian-session high) and either close[j] < L, or bar j+1 is a bearish
  displacement candle closing below L with high[j+1] ≤ high[j].
  Bullish is the mirror image. `sweep_extreme` = high[j] / low[j].
- **Displacement candle.** Body ≥ 0.7 × ATR14 and body ≥ 60% of range.
  ATR is used only to scale sizes; there is no directional indicator, no MA/RSI/MACD,
  and no MSS/BOS.
- **Order block.** Last opposite-colour candle before the displacement leg;
  entry at its proximal edge (high for bullish, low for bearish).
- **OTE.** Entry = leg high − 0.705 × (leg high − leg low) for longs (mirror for shorts).
- **Sessions (NY).** Asian 20:00–00:00, London 02:00–05:00, NY 07:00–11:00.
  Killzone filter ON: a setup may only be placed when its trigger bar closes inside
  London or NY, or Asian for XAUUSD/GBPJPY/AUDUSD. The 12:00–20:00 dead zone is always
  blocked when the filter is ON. Filter OFF = any hour.
- **News proxy.** No historical calendar exists, so only NFP is blocked
  (first Friday of each month, 08:15–08:45 NY). Monday/Friday get a tag, not a block.
- **SL buffer.** 0.1 × ATR14 of the entry TF beyond the anchor.

## Models

1. **M1: 4H FVG + LTF confirmation.** A fresh 4H FVG is tapped by an LTF wick. The
   tap dies if an LTF bar closes beyond the far edge, or if price stays inside the zone
   for more than 2 hours of LTF bars, or 16 h after the tap. The trigger is a new LTF FVG
   in the zone's direction. Entry is a limit at its proximal edge; the SL goes beyond
   the extreme of the LTF move since the tap. HTF selection ablation: `extreme`
   (highest bearish / lowest bullish fresh FVG) vs `any` fresh FVG.
2. **M2: Bias–Sweep–Entry.** Bias = side of the nearer unswept HTF pool (4H pivots over
   the last 30 bars, daily pivots over 20 days). Trigger = LTF sweep against the bias,
   then an opposing LTF FVG within 6 bars. Entry ablation: FVG / OB / OTE.
   SL = `sweep_extreme` + buffer.
3. **M3: 15M trend + 15M sweep + LTF refinement.** Trend = sign of the OLS slope of
   15M closes over the last 10 trading days, used only when R² ≥ 0.30 (otherwise the
   regime is ranging and skipped). Trigger = 15M sweep against the trend. Entry = the
   lowest bullish / highest bearish entry-TF FVG formed within 1 h after the sweep.
   SL = 15M `sweep_extreme` + buffer.
4. **M4: 4H swing trend + 0.705 OTE.** Trend = last two confirmed 4H pivot highs and
   lows (HH+HL up, LH+LL down). An unswept 4H pivot ≥ 2 weeks old must rest beyond the
   leg (target liquidity). Limit at 0.705 of the latest confirmed leg; SL beyond the leg
   extreme (never at an FVG edge). Order expires after 30 4H bars, or when the leg
   extreme is exceeded before the fill. The killzone filter does not apply.
5. **SMT/DXY overlay.** USD majors (EUR, GBP, AUD, NZD vs USD): rank the 5-day change.
   Block shorts on the strongest and longs on the weakest. USDJPY / XAUUSD: block trades
   against the 4H DXY swing trend (synthetic basket in phase 1, DOLLAR.IDX in phase 2).
   GBPJPY and indices: no overlay.

## Execution model

- Bid candles. Longs fill at ask (bid + spread). SL/TP use the side that closes the
  trade. Spread = config round-trip spread × 1.0 (London/NY), × 1.5 (Asian), × 2.0
  (other hours). Stop slippage: 0.2 pip FX, 0.10 XAU, 0.25 US500, 0.75 NAS100.
  Commission defaults to 0, because the config spreads are standard-account
  (commission-inclusive) levels; it is a parameter.
- If SL and TP fall in the same bar, the SL counts first. On the fill bar only the SL is checked.
- A pending limit is cancelled if TP is reached first, if a bar closes beyond the SL, or
  at expiry (M1–M3: 8 h after placement).
- One live order or position per model × symbol × variant. Setups that arrive while
  one is live are skipped.
- TP modes: fixed 3R, fixed 2R, fixed 1.5R, opposing liquidity (nearest unswept
  entry-TF pivot beyond entry, min 1R), and 3R with breakeven once +2R is reached.

## Matrix

Models 1–3 × TP (5) × entry TF (15M/5M/1M) × killzone (on/off) × SMT (on/off), plus the M1
HTF selection and M2 entry-type ablations. M4 × TP (5) × SMT (on/off).
Every cell is reported with: trades, decided WR, PF, expectancy (R), max DD at 1% risk,
IS vs pseudo-OOS expectancy (retention), and a day-clustered bootstrap p-value. The
p-value is listed next to the Bonferroni threshold for the number of cells.
Walk-forward efficiency: rolling 24-month selection / 6-month test. In each fold the
best cell by IS expectancy is chosen, and WFE = mean test expectancy ÷ mean selected-IS
expectancy.

## Clarifications (added while coding, before any round-7 result was computed)

- Minimum stop: a setup is skipped when its risk is below 2 × the base spread
  (otherwise costs alone decide the trade).
- Maximum holding time: 5 trading days for M1–M3, 20 for M4, then exit at the bar close
  (outcome TIME, excluded from the decided win rate, included in expectancy and PF).
- FVG choice after a sweep/tap: the first valid FVG in the trade direction. Placing on the
  lowest/highest FVG in the window would need the window to end first, i.e. look-ahead.
  In practice the first FVG of a leg is its lowest (bullish) / highest (bearish).
- Opposing-liquidity TP: the nearest live pool at least 1R away; 3R if there is none.
- Order blocks: entry at the OB candle's high (bullish) / low (bearish).
- Pending orders also cancel on a bar that closes beyond the SL. M4 orders also cancel
  if the leg extreme is exceeded before the fill.
- Breakeven (be2_tp3): the stop moves to the fill price after a bar reaches +2R. This is
  not checked on the fill bar.
