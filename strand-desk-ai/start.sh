#!/usr/bin/env bash
# One-click launcher: backend + autonomous scheduler on :8000 (also serving the built PWA),
# preview server on :5173, then opens the browser. Ctrl-C stops everything.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -x .venv/bin/python ]; then
  echo "[strand] creating virtualenv (.venv)"
  "$PY" -m venv .venv
fi
VPY=.venv/bin/python
if ! "$VPY" -c "import fastapi, lightgbm, duckdb, polars" 2>/dev/null; then
  echo "[strand] installing pinned backend dependencies (pre-built wheels only)"
  "$VPY" -m pip install --upgrade pip >/dev/null
  "$VPY" -m pip install --only-binary ":all:" -r backend/requirements.txt
fi
if [ ! -f backend/storage/market.duckdb ]; then
  echo "[strand] first run: downloading genuine market history (a few minutes)"
  "$VPY" -m backend.data.store --bootstrap
fi
if [ ! -f backend/storage/strategy_status.json ]; then
  echo "[strand] running the walk-forward validation audit"
  "$VPY" -m backend.validation.run_audit
fi
HAS_NPM=0; command -v npm >/dev/null 2>&1 && HAS_NPM=1
if [ ! -f frontend/dist/index.html ] && [ "$HAS_NPM" = 1 ]; then
  echo "[strand] building the PWA"
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi
PIDS=()
cleanup() { echo; echo "[strand] stopping"; for p in "${PIDS[@]:-}"; do kill "$p" 2>/dev/null || true; done; }
trap cleanup EXIT INT TERM
"$VPY" -m uvicorn backend.api.main:app --host 127.0.0.1 --port 8000 &
PIDS+=($!)
if [ "$HAS_NPM" = 1 ] && [ -f frontend/dist/index.html ]; then
  (cd frontend && npx vite preview --port 5173 --strictPort >/dev/null 2>&1) &
  PIDS+=($!)
fi
for _ in $(seq 1 60); do
  curl -fs http://127.0.0.1:8000/api/health >/dev/null 2>&1 && break
  sleep 1
done
URL=http://localhost:8000
[ -f frontend/dist/index.html ] || URL=http://localhost:8000/docs
echo "[strand] STRAND DESK running at $URL (preview: http://localhost:5173)"
if command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL" >/dev/null 2>&1 || true
elif command -v open >/dev/null 2>&1; then open "$URL" || true; fi
wait
