# STRAND DESK AI

A quantitative signal terminal for 12 crypto perpetuals (Hyperliquid), 7 FX pairs, gold and 5 equity indices (Yahoo). It publishes a trade only when a validated strategy passes every gate. Otherwise it says `NO QUALIFIED TRADE — MARKET CONDITIONS DO NOT SATISFY REQUIRED EDGE`. Every signal, resolution, scan, briefing and admin action is appended to a SHA-256 hash-chained ledger.

## Run it

```bash
./start.sh          # macOS / Linux
start.bat           # Windows
docker compose up   # anything with Docker
```

The first run creates `.venv`, installs the pinned wheels, downloads market history (about 5 minutes, because Hyperliquid rate-limits), runs the validation audit and builds the PWA. It then serves everything on http://localhost:8000, with a preview server on :5173.

- **Install as an app:** use the **Install App** button in the navbar (Chrome/Edge), or Share → Add to Home Screen on iOS.
- **Desktop window:** `cd desktop && npm install && npm start` (Electron). Set `STRAND_SPAWN_BACKEND=1` to let the window start the backend itself.
- **Optional settings** (`.env` in this folder): `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` for alerts, `STRAND_ADMIN_TOKEN` to protect admin actions.

## How a signal is decided

1. **Nine engines** (`backend/engine/engines.py`) compute causal features on closed 1h bars. Order-book (E2 L2) and open-interest (E4) data have no public history, so they are live telemetry only.
2. **26 validated strands** vote −1/0/+1 (`strands.py`). Four more are live-only.
3. **Eight strategy families** fire on fixed rules, routed by regime (`strategies.py`).
4. **Per R:R tier (1:1, 1:1.5, 1:2):** LightGBM → isotonic calibration → a selection cut chosen on a purged calibration slice (`calibration.py`).
5. **Five-stage gate** (`decision.py`):
   - contradiction ≤ 0.35
   - positive net expectancy
   - still positive at 1.5× cost with a 1-bar delay
   - half-life ≥ 15 min
   - selective abstention: PRODUCTION status, fresh feed, no shock, kill switch off, correlation with open signals ≤ 0.75

## Validation

`python -m backend.validation.run_audit` writes `VALIDATION_REPORT.md`. It uses a purged expanding walk-forward with an intra-bar rule that counts stop-and-target-in-one-bar as a loss.

A (family, tier) pair becomes **PRODUCTION** only if it passes all of these:
- at least 100 out-of-sample trades
- Beta-Binomial calibrated win rate inside the tier's target range (65–72%, 60–66%, 52–60%)
- PF ≥ 1.25
- Deflated Sharpe ≥ 0.95
- block-bootstrap P(E ≤ 0) < 0.05
- positive under the stress tests
- half-life ≥ 15 min

Negative expectancy means **RETIRED**. Anything in between is **EXPERIMENTAL** and is paper-tracked as SHADOW signals.

## Gates

| Phase | Command |
|---|---|
| 1 | `python -m backend.data.store --bootstrap && pytest backend/tests/test_phase1_data.py` |
| 2 | `pytest backend/tests/test_phase2_engine.py` |
| 3 | `python -m backend.validation.run_audit && pytest backend/tests/test_phase3_validation.py` |
| 4 | `pytest backend/tests/test_phase4_api.py` |
| 5 | `cd frontend && npm install && npm run build` |
| 6 | `python scripts/e2e_check.py` (live backend, live scan, every endpoint) |

`.github/workflows/strand_desk.yml` runs all six gates against the real APIs on every push to `strand-desk`. It publishes the store, ledger, report and gate logs to the `strand-data` branch, and the store is restored on the next run, so crypto history grows past Hyperliquid's 5000-candle window.

## Deviations from the v3.0 directive (deliberate)

- **Yahoo data path:** pinned `yfinance==0.2.51` is refused by Yahoo. The adapter tries it first, then reads the same Yahoo chart endpoint directly with `httpx`. Both are genuine Yahoo bars, and the `source` column records which one was used.
- **FX/index costs:** 0.02% FX, 0.03% gold and indices. Crypto uses the directive's 0.06%.
- **FX/index history:** 1h history is 729 days, not 60–180, and daily history is 5 years. More data gives a sterner test.
- **No pyarrow:** the pinned stack lacks it, so DuckDB↔Polars transfer goes through Parquet files and row fetches.
