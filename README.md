# MajorPulse FX Terminal

**Live:** https://eliokondev.github.io/majorpulse-fx/ (GitHub Pages, rebuilt by `deploy_pages.yml` whenever `web/` changes; data refreshes from `/data` every scan)

An autonomous signals terminal for the 10 most liquid G10 pairs (EUR/USD, GBP/USD, USD/JPY, USD/CAD, AUD/USD, USD/CHF, NZD/USD, EUR/GBP, EUR/JPY, GBP/JPY), running at a **$0/month** infrastructure cost. Since spec v3 the engine also tracks 12 liquid crosses (for pooled validation and, if a strategy ever passes, for signals) and 6 more crosses that only feed the 28-pair currency-strength matrix.

> **Current state (2 Dec 2026): 0 modules ACTIVE, by design.** The pre-registered pooled test in research round 3 found no strategy with a 60% win rate at R:R ≥ 1:1 after costs, and showed that the three previously ACTIVE modules lose money when their rules are applied to all 22 pairs. They are quarantined (`POOLED_QUARANTINE` in `engine/config.py`). See "Research round 3" below and `research/results/ROUND3_REPORT.md`.

- **Engine** (`/engine`, Python): free data feeds → DXY and 8-currency strength gates → 3 regime-gated strategies → structural R:R resolver → news circuit breaker → portfolio exposure rules → paper-trading ledger.
- **Automation** (`/.github/workflows`): `hourly_scanner.yml` at :01 of every hour 07:01–17:01 UTC Mon–Fri, right after each H1 close; `signal_scanner.yml` every 15 minutes for the M15 module (D) and paper tracking; `nightly_validation.yml` for validation. All of them commit JSON state to `/data`.
- **Terminal** (`/web`, React + Vite + Tailwind + TradingView Lightweight Charts): a static site that reads `/data` straight from GitHub.

> **Honesty note.** The 60–70% win rate is a *target the gates enforce*, not a promise. A strategy-pair module publishes signals only after its out-of-sample results clear **≥60% WR, PF ≥1.45, ≥30 OOS trades, and Monte Carlo p95 drawdown ≤8%**. If no module passes, the board stays in "Scanning" mode on purpose. Nothing here is financial advice.

---

## How it works

```
GitHub Actions (cron)                          Static site (Vercel / CF Pages)
┌──────────────────────────────┐   commits   ┌──────────────────────────────┐
│ run_scan.py  every 15 min    │ ─────────▶  │ fetches /data/*.json from    │
│ run_validation.py  nightly   │   /data     │ raw.githubusercontent.com    │
└──────────────────────────────┘             └──────────────────────────────┘
```

| File | Purpose |
|---|---|
| `engine/config.py` | Pair metadata (pip size, spread, sessions, strategies, correlation groups), every threshold |
| `engine/data_fetcher.py` | yfinance → Dukascopy → TwelveData (optional key) fallback chain, Frankfurter sanity anchor, DXY (Yahoo → synthetic basket), ForexFactory calendar (fails **closed**) |
| `engine/indicators.py` | EMA, RSI, ATR, ADX, Bollinger, Asian range, PDH/PDL, FVG, fractal swings, unmitigated levels, look-ahead-safe HTF alignment |
| `engine/macro_filter.py` | 8-currency strength (−100…+100), Top-3/Bottom-3 gate, DXY gate for USD majors, H4 leg routing for crosses |
| `engine/signal_engine.py` | Strategies A/B/C, the Structural R:R Resolver, trade lifecycle simulator, news and portfolio filters |
| `engine/validator.py` | Walk-forward (9m train / 3m OOS, stepped 3m), 1,000-run Monte Carlo, auto-quarantine, live-paper gate |
| `engine/paper_tracker.py` | PENDING → ACTIVE → TP_HIT / SL_HIT / BE_HIT / EXPIRED ledger, plus stats and equity curve |
| `engine/run_scan.py`, `engine/run_validation.py` | Entry points used by the workflows |
| `engine/h1_strategies.py` | Spec v2 H1 strategies S1/S2/S3 |
| `engine/v3_strategies.py` | Spec v3 pre-registered families T1–T4, F1–F3, SE1–SE2 (all quarantined) |
| `research/PREREGISTRATION.md`, `research/round3.py`, `research/report_round3.py` | Round 3 protocol, pooled harness, report generator; results in `research/results/` |
| `scripts/export_long_history.py` + `export_long_history.yml` | Dukascopy M15 history from 2019 for all 28 pairs → `history-long` branch |

### Structural R:R (never forced)
The engine measures the distance from entry to the nearest opposing barrier (Asian range, PDH/PDL, unmitigated H1/H4 swings, or the 20 SMA for mean reversion), minus a 1.5-pip buffer:
- `< 1.2R` → **rejected**
- otherwise → the largest tier allowed for that strategy that fits (A: 1.5/2.0 · B: 1.3/1.5/2.0 · C: 1.2–1.5)
- `1:2.0` also needs H1 ADX > 25 or HTF trend alignment, and it moves SL to breakeven at +1R.

### Modelling assumptions (stated, not hidden)
- Bid M15 candles; the spread is charged on every trade. If SL and TP fall inside one candle, the **SL is assumed hit first**.
- Strategy A uses M15 for both the MSS and the FVG (no M5), so the history stays small enough for free CI.
- Strategy B "1.5×ATR beyond the pullback swing" is implemented as: stop distance = max(1.5×ATR, swing distance + 0.2×ATR).
- The walk-forward picks parameters from a small grid (always including the spec values) using **train data only**.
- Historical backtests cannot apply the news blackout (there is no free historical calendar); live scans do.
- Day boundaries for PDH/PDL use UTC midnight.

---

## Zero-cost deployment (about 5 minutes)

1. **Push this repo to GitHub as a *public* repo.** Public repos get unlimited free Actions minutes, and the site reads `data/` through `raw.githubusercontent.com`.
2. **Allow the workflows to commit:** *Settings → Actions → General → Workflow permissions →* **Read and write permissions** → Save.
3. **Run the first validation:** *Actions → Nightly Validation → Run workflow*. The first run downloads ~18 months of Dukascopy M15 history (20–40 min). Later runs are incremental through the Actions cache.
4. **Run a scan:** *Actions → Signal Scanner → Run workflow*. After that it runs by itself every 15 minutes, Mon–Fri.
5. **Deploy the terminal.** *GitHub Pages (used for the live site):* Settings → Pages → Source: **GitHub Actions**; `deploy_pages.yml` handles the rest. *Or Vercel* (needs the Vercel GitHub integration installed): *Add New → Project → import the repo*.
   - **Root Directory:** `web` (Framework preset: Vite)
   - **Environment variable:** `VITE_DATA_BASE = https://raw.githubusercontent.com/<you>/majorpulse-fx/main/data`
   - Deploy. `web/vercel.json` skips rebuilds when only `/data` changes, so bot commits never use up your deploy quota.
   - *Cloudflare Pages alternative:* build command `npm run build`, output `dist`, root `web`, with the same env var.

Without `VITE_DATA_BASE`, or if the live data can't be reached, the site shows the bundled **DEMO** seed with a clear banner.

### Optional
- `TWELVEDATA_API_KEY` repository secret: adds a third live price source (free tier). It isn't required.
- Regenerate the demo seed: `python scripts/make_demo_data.py`.

## Local development
```bash
pip install -r requirements.txt
python tests/test_pipeline.py        # offline end-to-end test on synthetic data
python -m engine.run_validation      # needs internet (Dukascopy)
python -m engine.run_scan            # needs internet (Yahoo / Dukascopy / ForexFactory)
cd web && npm install && npm run dev
```

## Limits worth knowing
- GitHub may start scheduled runs 5–15+ minutes late at busy times. The scanner re-checks the last 2 hours of closed candles and drops market signals older than 45 minutes.
- Browser alerts (chime + Notification) fire while the tab is open. True background push would need a push service.
- Yahoo intraday data covers ~60 days, which is enough for live scans. Backtests use Dukascopy.

## First real-data validation (2 Dec 2026)
18 months of Dukascopy M15 data, all 10 pairs: **0 of 18 modules pass the gates.** The spec rules fire rarely (about 0–3 out-of-sample trades per module over 9 months of OOS windows), and the setups that did fire won roughly 25–50% of the time. Exploring looser variants on the full history (which is in-sample, so optimistic) topped out near 48% WR / PF 1.25. The site runs in **strict mode** by design: no module publishes until it clears ≥60% WR, PF ≥1.45 and ≥30 OOS trades. Nightly validation re-tests every module automatically. To export the cached history for offline research, run the *Export History* workflow; it pushes the files to the `history-dump` branch.

## Strategy research, round 1 (2 Dec 2026)
Protocol: 36 months of Dukascopy M15 data. The first 24 months were used for exploration; the last 12 months were a **sealed holdout**, opened once. Code is in `research/`.

- Three simpler families (Asian-sweep reversal, H1 trend pullback, Bollinger re-entry) × 128 parameter sets × 10 pairs.
- **In aggregate, every family was breakeven or negative after spread** (PF 0.83–1.00, WR 38–43%).
- 17 pair-specific cells looked strong in exploration (WR ≥55%, PF ≥1.45). **On the holdout they pooled to 41% WR / PF 0.93**: overfitting, as expected from testing ~1,000 cells.
- The one cell family that held up was the **H1 trend pullback on EUR/JPY** (holdout 65–74% WR, but only ~20 trades).

That pattern became **Strategy D (H1 Trend Pullback)** on the 7 trend pairs. It was chosen *after* looking at the data, so its backtest is optimistic. It earns live signals only by passing the same walk-forward gates, and the live paper-trading gate (≥20 closed trades at ≥60% WR / PF ≥1.45) is the only fully clean test.

## Strategy research, round 2 (2 Dec 2026)
Changes: R:R tiers now start at **1:0.8 and 1:1.0** (user decision); added optional tier caps (bank profit *inside* the structural runway); added an **M30 entry timeframe**; added a fourth family, an RSI(2) trend pullback. Same protocol: 24-month exploration, 12-month holdout.

- 4 families × M15/M30 × 4 tier caps × 10 pairs → 2,312 cells with ≥40 trades.
- **Lower caps raise win rate but not profit:** capping at 1:0.8 lifts WR to ~50–55%, but every family's aggregate PF stays **below 1.0** after spread (0.63–0.94).
- **M30 vs M15:** M30 was marginally better for mean-reversion and sweep setups (PF +0.03–0.05), but still unprofitable overall.
- 33 cells passed the gates in exploration. **On the holdout they pooled to 41% WR / PF 0.58.**
- With the 1:0.8 floor in production, **EUR/JPY Strategy D fell to 57.3% WR (PF 1.80, 75 trades) and was quarantined.** The newly admitted low-runway setups were weaker than the ones the old 1:1.3 floor allowed.

## Spec v2: H1 engine (2 Dec 2026)
- **Strategies** (`engine/h1_strategies.py`): S1_BREAKOUT (R:R 1.2–2.0), S2_SWEEP (1.0–1.8), S3_REVERSION (1.0–1.5), evaluated on H1 candles closing 07:00–17:00 UTC. Rules: half-spread adverse entry slippage, stops under 6 pips rejected, target = min(max R, 0.92 × structural runway), and a breakeven stop (+0.5 pip) at +1R for targets ≥1.5R.
- **Costs:** the round-trip spread per pair from the spec (1.5–2.5 pips) is charged on every trade, including Strategy D.
- **Strength matrix:** 24h % ROC, netted per currency and rank-normalised to −100…+100.
- **Validation:** last 730 days of H1, 70% in-sample / 30% out-of-sample. Gate: ≥15 OOS trades, decided WR ≥60% (breakevens excluded), PF ≥1.35, Monte Carlo p95 drawdown ≤8.5%, plus the live paper gate.
- **Not in the spec:** H1 trades still open after 72 hours are closed at market. Trades are walked on H1 bars with SL checked before TP.

**First real-data result:** 2 of 20 H1 modules pass (NZD/USD S1, EUR/JPY S2). Both were weak in-sample (NZD/USD S1: 30% decided WR, PF 0.52 in IS), so their OOS pass on 16–18 trades may be luck. The live paper gate will quarantine them if real results fall short. EUR/JPY Strategy D remains active (60.7% WR, PF 2.02 at the 2.1-pip spread).

## Research round 3: pooled, pre-registered (2 Dec 2026)

**Protocol** (`research/PREREGISTRATION.md`, committed before any data was loaded):
- **Universe:** 22 tradeable pairs (10 G10 + AUD/JPY, CAD/JPY, CHF/JPY, NZD/JPY, EUR/AUD, EUR/CAD, EUR/CHF, GBP/AUD, GBP/CAD, GBP/CHF, AUD/NZD, AUD/CAD; spreads 2.2–3.8 pips), plus 6 strength-only crosses, so every currency is measured against all 7 others.
- **Data:** Dukascopy M15 bid, 2019-01-01 → 2026-12-02 (exported by `export_long_history.yml`; no gaps, crosses consistent with their USD legs to under 1 bp).
- **Splits:** warm-up 2019; development 2020-01 → 2025-11; sealed holdout 2025-12 → now, to be opened once and only for variants that pass development.
- **Pooled:** one fixed parameter set per variant, applied to all 22 pairs. No per-pair tuning, no pair selection.
- **Multiple testing:** 12 hypotheses; day-clustered bootstrap p-value < 0.05/12 = 0.0042 (Bonferroni).
- **Gate:** at least 200 trades, decided WR ≥ 60%, PF ≥ 1.35, plus the p-value; on the holdout: decided WR ≥ 60%, PF ≥ 1.35, MC p95 drawdown ≤ 8.5%.
- **Look-ahead fix:** `indicators.unmitigated_levels` used to read the still-forming H1/H4 bar when deciding whether a swing had been traded through. It now checks closed M15 bars only. Effect on EUR/JPY D, 2020–25: PF 1.04 → 0.95.

**Families tested:**
- **T1–T4:** daily trend + H1 pullback (time-series momentum).
- **F1–F3:** 4 pm London fix reversal.
- **SE1–SE2:** local-trading-hours seasonality.
- The three ACTIVE modules re-tested on all pairs.

**Result: 0 of 12 pass development; the holdout stays sealed.**

| Variant | Trades | Raw WR | Decided WR | PF | Exp. (R) | p |
|---|---|---|---|---|---|---|
| T1 daily trend + H1 pullback | 3,805 | 32.1% | 36.6% | 0.73 | −0.162 | 1.00 |
| T2 (min 1:1.3) | 2,724 | 27.4% | 33.1% | 0.72 | −0.167 | 1.00 |
| T3 (vol band) | 1,783 | 31.5% | 36.1% | 0.70 | −0.179 | 1.00 |
| T4 (60d momentum) | 3,661 | 32.5% | 37.1% | 0.74 | −0.150 | 1.00 |
| F1 fix reversal k=0.5 | 11,058 | 32.4% | 37.1% | 0.59 | −0.271 | 1.00 |
| F2 month-end fix | 747 | 29.6% | 35.5% | 0.62 | −0.242 | 1.00 |
| F3 fix reversal k=1.0 | 7,472 | 28.6% | 34.1% | 0.57 | −0.284 | 1.00 |
| SE1 Europe hours | 8,305 | 32.8% | 36.3% | 0.60 | −0.244 | 1.00 |
| SE2 Americas hours | 10,079 | 37.0% | 38.3% | 0.53 | −0.211 | 1.00 |
| D (was ACTIVE on EUR/JPY) | 3,704 | 36.3% | 40.2% | 0.75 | −0.125 | 1.00 |
| S1_BREAKOUT (was ACTIVE on NZD/USD) | 3,136 | 33.6% | 37.6% | 0.80 | −0.113 | 1.00 |
| S2_SWEEP (was ACTIVE on EUR/JPY) | 1,874 | 28.8% | 35.1% | 0.77 | −0.135 | 1.00 |

**What the numbers say:**
- **Before costs every family is roughly breakeven** (−0.06R to +0.06R per trade).
  - The fix reversal has a small real edge (+0.03 to +0.06R gross), but its ~11-pip stops make costs about 0.2R per trade.
  - A 60% win rate at R:R ≥ 1:1 needs roughly +0.3R gross, about five times the largest effect found.
- **No single cell passes either.** Of the 240 variant × pair cells, none reaches 60% decided WR with PF ≥ 1.35 and ≥ 30 trades, and only 18 have PF > 1. There is nothing to cherry-pick.
- **The former ACTIVE modules were regime luck.**
  - EUR/JPY D lost in 2020–23 (PF 0.60–0.88 most years) and won in 2024–25 (PF 1.35–1.46). Its production pass came from that recent window.
  - Under the pre-registered rule (pooled PF < 1.0 means quarantine), all three are quarantined.

Full per-variant and per-pair tables, with descriptive IS / OOS splits and Monte Carlo drawdowns: `research/results/ROUND3_REPORT.md`. The trade log is in `research/results/dev_trades.csv.gz`. Reproduce with:

```bash
python -m research.round3 --data <dir with *_M15.csv.gz from the history-long branch>
python -m research.report_round3
```

**Status of the holdout:** sealed (`research/results/HOLDOUT_OPENED.json` does not exist). A future round can pre-register new hypotheses, develop on 2020–2025, and use the holdout once.

## Research round 4: Candle Range Theory (CRT), 2 Dec 2026

Pre-registered in `research/PREREGISTRATION_R4.md` before any CRT result existed; same data, 22 pairs, costs and development period as round 3 (holdout still sealed). CRT rule: candle 2 sweeps candle 1's high (or low) and closes back inside its range; trade toward candle 1's opposite extreme (or the nearest structural barrier), stop beyond candle 2's extreme, R:R 1.0–2.0 unforced.

| Variant | Trades | Raw WR | Decided WR | PF | Exp. (R) | Gross exp. before costs | G10-only PF | p |
|---|---|---|---|---|---|---|---|---|
| CRT1 H4 | 15,810 | 31.9% | 35.9% | 0.57 | −0.283 | −0.02R | 0.65 | 1.00 |
| CRT2 D1 | 934 | 34.6% | 37.6% | 0.65 | −0.192 | −0.04R | 0.82 | 1.00 |
| CRT3 H1 | 25,540 | 31.8% | 35.0% | 0.48 | −0.389 | −0.01R | 0.56 | 1.00 |
| CRT4 H4, deep sweep + rejection half | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a |
| CRT5 H4 + M15 confirmation | 5,469 | 33.9% | 37.0% | 0.58 | −0.259 | −0.05R | 0.60 | 1.00 |

**Result: 0 of 5 pass. The holdout stays sealed.**
- CRT has no edge before costs (−0.01R to −0.05R gross); spread then adds −0.15R to −0.38R.
- CRT4 produced no trades: closing in C1's rejection half leaves a median 0.23R to C1's far side, and none of the 370 candidates reach the 1.0R minimum. The registered rules cannot produce a valid trade, and they were not changed.
- Of 88 variant × pair cells, 2 reach PF ≥ 1.35 with ≥ 30 trades; with 88 cells that is what chance produces, and pairs are not cherry-picked.
- Cumulative: 17 pre-registered hypotheses over rounds 3 and 4, none passing.

Reproduce: `python -m research.round4 --data <history-long dir>`. Results: `research/results/round4/`.
