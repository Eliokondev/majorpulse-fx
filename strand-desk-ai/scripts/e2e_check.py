"""Live end-to-end check (Gate 6).

Starts the real backend with its scheduler, which fetches live data from Hyperliquid,
the CCXT venues and Yahoo, triggers an immediate scan through the admin API, then checks
every REST endpoint against its schema, the SSE stream, the served PWA and the ledger,
and fails on any traceback in the server log.

    python scripts/e2e_check.py --out ci-logs/e2e.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.api import schemas as S  # noqa: E402

PORT = int(os.environ.get("STRAND_E2E_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}"
ENDPOINTS = [
    ("/api/health", S.HealthResponse), ("/api/scanner", S.ScannerResponse),
    ("/api/signals/active", S.ActiveSignalsResponse), ("/api/signals/history", S.SignalHistoryResponse),
    ("/api/analytics/performance", S.PerformanceResponse), ("/api/research/strands", S.ResearchResponse),
    ("/api/briefings/daily", S.BriefingsResponse), ("/api/ledger/verify", S.LedgerVerifyResponse),
    ("/api/ledger/records?limit=50", S.LedgerRecordsResponse), ("/api/candles?symbol=BTC&interval=15m&limit=100", S.CandlesResponse),
    ("/api/candles?symbol=EURUSD%3DX&interval=1h&limit=100", S.CandlesResponse),
]


def wait_health(client: httpx.Client, seconds: int) -> dict | None:
    for _ in range(seconds):
        try:
            r = client.get(f"{BASE}/api/health")
            if r.status_code == 200:
                return r.json()
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return None


def scan_runs(h: dict) -> int:
    return next((j["runs"] for j in h["jobs"] if j["id"] == "scan"), 0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="e2e.json")
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()
    log_path = Path(args.out).with_suffix(".server.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    report: dict = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "checks": {}, "ok": False}
    env = {**os.environ, "STRAND_SCHEDULER": "1", "PYTHONUNBUFFERED": "1"}
    with open(log_path, "w") as logf:
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.api.main:app", "--host", "127.0.0.1",
                                 "--port", str(PORT)], cwd=ROOT, env=env, stdout=logf, stderr=subprocess.STDOUT)
        try:
            with httpx.Client(timeout=120) as client:
                h = wait_health(client, 90)
                assert h, "backend never answered /api/health"
                # the scheduler's first scan starts ~3s after boot; wait for it, then trigger another explicitly
                t0 = time.time()
                while scan_runs(h) < 1 and time.time() - t0 < args.timeout:
                    time.sleep(5)
                    h = client.get(f"{BASE}/api/health").json()
                first = scan_runs(h)
                assert first >= 1, "scheduled scan never completed"
                r = client.post(f"{BASE}/api/admin/action", json={"action": "scan_now"})
                assert r.status_code == 200 and r.json()["ok"], r.text
                t1 = time.time()
                while scan_runs(h) <= first and time.time() - t1 < args.timeout:
                    time.sleep(5)
                    h = client.get(f"{BASE}/api/health").json()
                scan_job = next(j for j in h["jobs"] if j["id"] == "scan")
                report["scan_job"] = scan_job
                assert scan_runs(h) > first, "triggered scan did not complete"
                assert not scan_job["last_error"], f"scan error: {scan_job['last_error']}"
                for path, model in ENDPOINTS:
                    resp = client.get(f"{BASE}{path}")
                    ok = resp.status_code == 200
                    if ok:
                        model.model_validate(resp.json())
                    report["checks"][path] = {"status": resp.status_code, "schema_ok": ok, "bytes": len(resp.content)}
                    assert ok, f"{path}: HTTP {resp.status_code} {resp.text[:200]}"
                health = client.get(f"{BASE}/api/health").json()
                feeds = {}
                for f in health["feeds"]:
                    feeds[f["status"]] = feeds.get(f["status"], 0) + 1
                report["feeds"] = feeds
                report["stale"] = [f["symbol"] for f in health["feeds"] if f["status"] == "STALE_FEED"]
                crypto_fresh = sum(1 for f in health["feeds"] if f["interval"] == "15m" and f["status"] == "FRESH")
                assert crypto_fresh >= 10, f"only {crypto_fresh} crypto feeds fresh after a live scan"
                scan = client.get(f"{BASE}/api/scanner").json()
                report["scanner"] = {"rows": len(scan["rows"]), "priced": sum(1 for x in scan["rows"] if x["price"] is not None),
                                     "regimes": {x["symbol"]: x["regime"] for x in scan["rows"]},
                                     "candidates": sum(len(x["candidates"]) for x in scan["rows"]),
                                     "duration_s": scan["scan_duration_s"]}
                act = client.get(f"{BASE}/api/signals/active").json()
                report["signals"] = {"qualified": len(act["qualified"]), "shadow": len(act["shadow"]), "message": act["message"]}
                verify = client.get(f"{BASE}/api/ledger/verify").json()
                report["ledger"] = verify
                assert verify["ok"], f"ledger chain broken: {verify}"
                with client.stream("GET", f"{BASE}/api/stream?limit=1") as resp:
                    body = "".join(resp.iter_text())
                report["checks"]["/api/stream"] = {"status": resp.status_code, "hello": body.startswith("event: hello")}
                assert body.startswith("event: hello")
                if (ROOT / "frontend" / "dist" / "index.html").exists():
                    idx = client.get(f"{BASE}/")
                    man = client.get(f"{BASE}/manifest.webmanifest")
                    sw = client.get(f"{BASE}/sw.js")
                    report["checks"]["pwa"] = {"index": idx.status_code, "manifest": man.status_code, "sw": sw.status_code,
                                               "manifest_name": man.json().get("name") if man.status_code == 200 else None}
                    assert idx.status_code == 200 and "STRAND DESK" in idx.text
                    assert man.status_code == 200 and sw.status_code == 200
            report["ok"] = True
        except AssertionError as exc:
            report["error"] = str(exc)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
    log = log_path.read_text()
    report["server_tracebacks"] = log.count("Traceback (most recent call last)")
    if report["server_tracebacks"]:
        report["ok"] = False
        report.setdefault("error", "tracebacks in the server log")
    report["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    Path(args.out).write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({k: v for k, v in report.items() if k not in ("scanner",)}, indent=1, default=str)[:4000])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
