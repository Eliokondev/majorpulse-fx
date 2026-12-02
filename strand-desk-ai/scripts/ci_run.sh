#!/usr/bin/env bash
# Runs every phase gate that exists, records exit codes, never stops early.
# Usage (from strand-desk-ai/): scripts/ci_run.sh <log-dir>
set -u
LOG_DIR="${1:-ci-logs}"
mkdir -p "$LOG_DIR"
declare -A RESULT
run_gate () {
  local name="$1"; shift
  echo "=== $name: $*"
  local start=$(date +%s)
  bash -c "$*" > "$LOG_DIR/$name.log" 2>&1
  local code=$?
  RESULT[$name]="$code:$(( $(date +%s) - start ))"
  tail -n 25 "$LOG_DIR/$name.log"
  echo "=== $name exit $code"
}
run_gate gate1 "python -m backend.data.store --bootstrap && python -m pytest backend/tests/test_phase1_data.py"
[ -f backend/tests/test_phase2_engine.py ] && run_gate gate2 "python -m pytest backend/tests/test_phase2_engine.py"
[ -f backend/validation/run_audit.py ] && run_gate gate3 "python -m backend.validation.run_audit && python -m pytest backend/tests/test_phase3_validation.py"
[ -f backend/tests/test_phase4_api.py ] && run_gate gate4 "python -m pytest backend/tests/test_phase4_api.py"
[ -f frontend/package.json ] && run_gate gate5 "cd frontend && npm install --no-audit --no-fund && npm run build && test -f dist/manifest.webmanifest && test -f dist/sw.js"
[ -f scripts/e2e_check.py ] && run_gate gate6 "python scripts/e2e_check.py --out $LOG_DIR/e2e.json"
{
  echo "{"
  first=1
  for k in $(printf '%s\n' "${!RESULT[@]}" | sort); do
    IFS=: read code secs <<< "${RESULT[$k]}"
    [ $first -eq 0 ] && echo ","
    printf '  "%s": {"exit": %s, "seconds": %s}' "$k" "$code" "$secs"
    first=0
  done
  echo; echo "}"
} > "$LOG_DIR/gates.json"
cat "$LOG_DIR/gates.json"
for k in "${!RESULT[@]}"; do [ "${RESULT[$k]%%:*}" != "0" ] && exit 1; done
exit 0
