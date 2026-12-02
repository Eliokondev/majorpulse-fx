# Handoff prompt: MajorPulse FX Terminal

Copy everything below the line into the other AI.

---

## Your role
You are a senior quantitative FX researcher and full-stack engineer. You are taking over a working, deployed system called **MajorPulse FX Terminal**. Your job is to **find trading strategies that genuinely pass strict statistical gates on real data**, so the site publishes more frequent, trustworthy signals. Do **not** rebuild the infrastructure: it works.

- **Repo:** https://github.com/Eliokondev/majorpulse-fx (public)
- **Live site:** https://eliokondev.github.io/majorpulse-fx/
- **Read first:** `README.md` (sections "Strategy research, round 1", "round 2" and "Spec v2").

## What the owner wants (the target you are solving for)
- A $0/month, fully automated G10 forex signals site.
- **Signals on all 10 G10 pairs** (EUR/USD, GBP/USD, USD/JPY, USD/CAD, AUD/USD, USD/CHF, NZD/USD, EUR/GBP, EUR/JPY, GBP/JPY), with each pair covered by at least one ACTIVE module.
- A **verified 60%+ win rate** out of sample, after costs.
- **Structure-based R:R from 1:1.0 up to 1:2.0.** Targets are never forced past the nearest price barrier.
- Ideally **daily signals**, not a few per month. Extra pairs (see below) may be used to *prove* a strategy statistically, but the 10 pairs above must be covered.

## What already exists and works (do not rebuild)
- **Engine (Python, `/engine`):**
  - Data fallback chain: Yahoo → Dukascopy → TwelveData.
  - DXY from Yahoo, with a synthetic basket as fallback.
  - ForexFactory news blackout (30 minutes before / 15 after high-impact events; fails closed).
  - 8-currency strength matrix.
  - Structural R:R resolver.
  - Portfolio exposure cap (max 2 signals per currency; correlated pairs at 0.5R).
  - Paper-trading ledger.
- **Validation (`engine/validator.py`):** walk-forward testing, a 1,000-run Monte Carlo drawdown test, and auto-quarantine. A live paper-trading gate switches a module off if its first 20 closed trades fall below the thresholds.
- **Automation (GitHub Actions):**
  - Hourly H1 scanner at :01, 07:01–17:01 UTC, Mon–Fri.
  - 15-minute scanner for M15 modules.
  - Nightly validation.
  - GitHub Pages deploy.
  - The **Export History** workflow pushes 36 months of Dukascopy M15 data (10 pairs) to the `history-dump` branch for offline research.
- **Frontend (`/web`):** React + Vite + Tailwind + TradingView Lightweight Charts. Pages: signal board, chart drawer, and a verified-performance and quarantine audit table.
- **Research harness (`/research`):** candidate strategy families, a parallel grid runner, and the 24-month explore / 12-month holdout protocol.
- **Tests:** offline end-to-end tests in `tests/test_pipeline.py` (`python tests/test_pipeline.py`).

## Cost model (keep it; it is realistic)
- **Round-trip spread per trade, in pips:**

| Pair | Spread | Pair | Spread |
|---|---|---|---|
| EUR/USD | 1.5 | USD/CHF | 1.8 |
| GBP/USD | 1.6 | NZD/USD | 1.9 |
| USD/JPY | 1.5 | EUR/GBP | 2.0 |
| USD/CAD | 1.8 | EUR/JPY | 2.1 |
| AUD/USD | 1.6 | GBP/JPY | 2.5 |

- **Slippage:** H1 strategies also pay half the spread on entry.
- **Fills:** bid candles. If the stop and the target fall inside the same candle, the **stop is assumed hit first**.

## Validation gates a module must pass to go live
- **H1 modules:** the last 730 days of H1 data, split 70% in-sample / 30% out-of-sample. The out-of-sample part needs:
  - at least 15 trades;
  - a decided win rate of 60% or more (breakeven exits excluded);
  - a profit factor of 1.35 or more;
  - a Monte Carlo 95th-percentile drawdown of 8.5% or less at 1% risk per trade.
- **M15 modules:** rolling walk-forward over 36 months (9 months train / 3 months test, stepped 3 months). The test periods need at least 30 trades, a 60% win rate, a profit factor of 1.45, and a Monte Carlo drawdown of 8% or less.

## Actual results so far (all on real data, costs included)
1. **Original M15 strategies (spec v1):** Liquidity Sweep + Market Structure Shift + Fair Value Gap, EMA pullback, Bollinger squeeze reversion. **0 of 18 passed.** They fired 0–3 times per out-of-sample window and won about 25–50%.
2. **Research round 1:** 3 simpler families × 128 parameter sets × 10 pairs. Every family **broke even or lost after spread (PF 0.83–1.00)**. The 17 cells that looked good in exploration pooled to **41% WR / PF 0.93 on the sealed holdout**: classic overfitting.
3. **Research round 2:** 4 families (adding an RSI(2) pullback) × M15 and M30 × 4 target caps × 10 pairs, giving 2,312 cells.
   - Smaller targets (1:0.8) push win rates to 50–55%, but **PF stays below 1**.
   - M30 was only marginally better than M15.
   - The 33 cells that passed in exploration pooled to **41% WR / PF 0.58 on the holdout**.
4. **Owner's spec v2 (H1 strategies):** S1 session breakout + first pullback, S2 previous-day-high/low sweep reversal, S3 Bollinger range reversion. **18 of 20 fail, most with PF below 1.**
5. **Currently ACTIVE (3 of 27 modules):**

| Module | Test trades | Decided WR | PF | Notes |
|---|---|---|---|---|
| EUR/JPY "D" H1 Trend Pullback (M15 entries) | 61 | 60.7% | 2.02 | Most robust. Minimum R:R must stay at 1:1.3; dropping it to 1:0.8 cut WR to 57%. |
| NZD/USD S1 Breakout | 18 | 70.6% | 4.67 | **Suspect:** in-sample was 30% decided WR, PF 0.52. |
| EUR/JPY S2 Sweep | 16 | 61.5% | 2.47 | **Suspect:** in-sample 45%, PF 1.26; tiny sample. |

   Expected output today is **a handful of signals per month**.

## The core challenge (why this is hard)
- **The maths:** 60%+ win rate *and* at least 1:1 R:R means expectancy of at least +0.2R per trade before costs. Spread costs about 0.05–0.15R per trade on these stop sizes. That is an elite edge, and simple technical rules on liquid G10 pairs rarely produce it.
- **Win rate alone is misleading.** Shrinking targets raises win rate, but expectancy stays negative (55% at 1:0.8 is a losing system).
- **Small samples.** Most setups fire only 10–60 times over two to three years per pair, so a 60% win rate on 16 trades is statistically indistinguishable from 45%.
- **Multiple testing.** Every extra variant tested raises the chance that one passes by luck. Round 1 and round 2 both showed exploration winners collapsing on unseen data.
- **Signal-seller claims** (e.g. "67% on 7 pairs daily") usually leave out spread, use tiny targets, or come with large drawdowns. One MQL5 listing at 67% WR showed a 42% drawdown.

## Why more currency pairs can help, and the catch
**Benefits:**
- **More trades, more evidence.** A strategy with a real but small edge needs hundreds of trades to prove it. Spreading one rule set across 20–28 pairs instead of 10 multiplies the sample, so the gates can tell a real edge from noise.
- **More signals per day:** this is the owner's actual goal.
- **Diversification:** less dependence on one pair's regime, which smooths drawdowns and helps the Monte Carlo gate.
- **Pooled validation:** evaluate one rule set on all pairs at once, instead of hand-picking pair-by-pair winners (which is what overfits).

**Catches:**
- **Costs:** adding exotics or wide-spread crosses raises costs sharply. Stick to liquid crosses: AUD/JPY, CAD/JPY, CHF/JPY, NZD/JPY, EUR/AUD, EUR/CAD, EUR/CHF, GBP/AUD, GBP/CAD, GBP/CHF, AUD/NZD, AUD/CAD. Add realistic spreads for each (roughly 2–4 pips).
- **Correlation:** many crosses move together, so "more pairs" adds less independent evidence than it looks. Keep the portfolio exposure cap, and judge results by currency exposure as well as pair count.
- **Overfitting:** more pairs × more variants means more false positives. Gate on **pooled** results and use a correction (e.g. Bonferroni, or a deflated Sharpe / White's Reality Check), not the best single cell.

## What I want you to do
1. **Expand the universe** to about 20–28 liquid pairs:
   - Add them to `engine/config.py` with pip sizes and realistic spreads.
   - Dukascopy instrument codes use the format `EUR-AUD`.
   - Update the strength matrix to use the extra crosses.
2. **Change the validation philosophy:**
   - Validate each strategy **pooled across all pairs** with one fixed parameter set.
   - Require the pooled out-of-sample result to pass, with a multiple-testing correction.
   - Publish signals on every pair for a strategy that passes in the pool. Don't cherry-pick pairs.
   - Keep a sealed holdout (e.g. the most recent 9–12 months) that is opened **once**.
3. **Research strategies with a plausible structural reason to work**, e.g.:
   - time-of-day / session seasonality;
   - post-news drift;
   - H4/daily trend continuation with H1 entries;
   - end-of-month / fix flows;
   - volatility-regime filters.
   Avoid infinite indicator-parameter grids.
4. **Report honestly:** trade count, decided win rate *and* raw win rate, profit factor, expectancy in R, Monte Carlo drawdown, and in-sample vs out-of-sample. If nothing passes, say so. Don't loosen the gates or the cost model to manufacture a pass.
5. **Keep the existing three ACTIVE modules** unless your pooled validation proves them worse. Keep all infrastructure, workflows and the UI.
6. **Ship it:** push to the repo; the workflows run validation and scanning automatically. Update `README.md` with the protocol and results.
7. **Generate a new prompt (mandatory final step).** See the next section.

## Final deliverable: a new, self-contained build prompt
Once you have found the fix, meaning strategies that pass the gates on the 10 pairs, write a **new prompt** in the same style as the owner's original specs. Save it as `PROMPT_V3.md` in the repo and also paste it in your final reply. It must be complete enough that any capable AI could rebuild or maintain the system from it alone, with no other context. Include:

1. **Objective:** pairs covered, win-rate and R:R targets, $0 infrastructure.
2. **Exact pair configuration:** symbol, pip size, round-trip spread, category, and the strategies routed to each pair.
3. **Exact strategy rules for every ACTIVE strategy:**
   - timeframe(s) and session windows;
   - entry conditions;
   - stop placement;
   - structural barrier / target logic and R:R range;
   - breakeven rule.
   Write each as precise formulas, with every parameter value. No vague wording.
4. **Filters:** strength matrix, DXY, news blackout, portfolio exposure cap.
5. **Cost model and fill assumptions.**
6. **Validation protocol and gates,** including the pooled / multiple-testing method and the sealed holdout.
7. **Verified results table:** per strategy and per pair, with out-of-sample trades, raw and decided win rate, profit factor, expectancy (R), Monte Carlo p95 drawdown, and in-sample vs out-of-sample. These must be the real numbers from your runs, with the data date range stated.
8. **Automation schedule, file layout, and frontend requirements:** the existing ones, plus any changes you made.
9. **Known limitations and risks:** sample size, regime dependence, correlation between pairs.

**If you cannot hit the full target**, still write `PROMPT_V3.md`, but for the **best configuration that genuinely passes**. State clearly which pairs are covered, the real win rates, and what is still missing. Do not describe a target the data doesn't support as if it were achieved.

## Constraints
- $0/month only: GitHub Actions, GitHub Pages, free data feeds. No API keys required (TwelveData is optional).
- Never place a target beyond the nearest structural barrier, and never force an R:R.
- No look-ahead: higher-timeframe values only after their candle closes (`indicators.align_htf` does this).
- Every number shown on the site must come from real data with costs applied. Demo data must be labelled DEMO.
