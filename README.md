# MajorPulse FX Terminal

**Live:** https://eliokondev.github.io/majorpulse-fx/ (GitHub Pages, rebuilt by `deploy_pages.yml` whenever `web/` changes; data refreshes from `/data` every scan)

An autonomous signals terminal for the 10 most liquid G10 pairs (EUR/USD, GBP/USD, USD/JPY, USD/CAD, AUD/USD, USD/CHF, NZD/USD, EUR/GBP, EUR/JPY, GBP/JPY), running at a **$0/month** infrastructure cost.

- **Engine** (`/engine`, Python): free data feeds → DXY and 8-currency strength gates → 3 regime-gated strategies → structural R:R resolver → news circuit breaker → portfolio exposure rules → paper-trading ledger.
- **Automation** (`/.github/workflows`): a scan every 15 minutes on weekdays, plus a nightly walk-forward validation that commits JSON state to `/data`.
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
