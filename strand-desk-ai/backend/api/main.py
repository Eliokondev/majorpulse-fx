"""FastAPI app: REST endpoints, server-sent events and the built PWA.

    uvicorn backend.api.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.api import schemas as S
from backend.api.scheduler import DeskService
from backend.config import ADMIN_TOKEN, CRYPTO, FRONTEND_DIST, NO_TRADE_MESSAGE, TIERS, all_symbols
from backend.engine.strands import registry
from backend.engine.strategies import FAMILIES, FAMILY_BY_CODE


def _signal_out(s: dict) -> dict:
    res = s.get("resolution") or {}
    return {**{k: s.get(k) for k in S.Signal.model_fields if k in s}, "state": s.get("state", "ACTIVE"),
            "exit_price": res.get("exit_price"), "exit_ts": res.get("exit_ts"), "realized_r": res.get("realized_r"),
            "opened_hash": s.get("opened_hash"), "resolved_hash": s.get("resolved_hash")}


def _strategy_out(svc: DeskService, s: dict) -> dict:
    post = s.get("posterior") or {}
    pf = s.get("profit_factor")
    return {
        "family": s["family"], "family_name": FAMILY_BY_CODE[s["family"]].name, "tier": s["tier"], "status": s["status"],
        "n": s["n"], "win_rate": s.get("win_rate"), "calibrated_wr": post.get("mean"),
        "calibrated_ci": [post["ci_low"], post["ci_high"]] if "ci_low" in post else None,
        "profit_factor": None if pf in (None, float("inf"), "inf", "Infinity") else pf,
        "expectancy_r": s.get("expectancy_r"), "max_drawdown_r": s.get("max_drawdown_r"),
        "mc_dd_p95": (s.get("bootstrap") or {}).get("max_dd_p95"), "dsr": s.get("dsr"),
        "bootstrap_p": (s.get("bootstrap") or {}).get("p_expectancy_le_0"),
        "delayed_expectancy_r": s.get("delayed_expectancy_r"), "half_life_minutes": s.get("half_life_minutes"),
        "live_threshold": s.get("live_threshold"), "failed_gates": s.get("failed_gates", []),
        "enabled": s["family"] not in svc.flags.disabled_strategies,
    }


def create_app(service: DeskService | None = None, start_scheduler: bool | None = None) -> FastAPI:
    run_scheduler = start_scheduler if start_scheduler is not None else os.environ.get("STRAND_SCHEDULER", "1") != "0"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = service or DeskService()
        svc.bus.loop = asyncio.get_running_loop()
        app.state.svc = svc
        if run_scheduler:
            svc.start()
        yield
        svc.stop()

    app = FastAPI(title="STRAND DESK AI", version="3.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    def svc(request: Request) -> DeskService:
        return request.app.state.svc

    @app.get("/api/health", response_model=S.HealthResponse)
    def health(request: Request):
        sv = svc(request)
        feeds = sv.store.feed_statuses()
        head = sv.ledger.head()
        v = sv.validation or {}
        return {
            "ok": True, "server_time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            "started_at": sv.started_at.strftime("%Y-%m-%d %H:%M:%S UTC"), "kill_switch": sv.flags.kill_switch,
            "disabled_strategies": sorted(sv.flags.disabled_strategies), "models_loaded": sorted(sv.models),
            "audit_run_id": v.get("run_id"), "audit_generated_at": v.get("generated_at"),
            "ledger_length": sv.ledger.count(), "ledger_head": head["record_hash"] if head else None,
            "scheduler_running": sv.scheduler is not None, "jobs": sv.job_statuses(),
            "feeds": [{**f, "symbol": s, "last_close_ts": sv.store.last_close_ts(s, f["interval"])} for s, f in feeds.items()],
            "production_strategies": sv.production_count(),
            "message": NO_TRADE_MESSAGE if sv.production_count() == 0 else f"{sv.production_count()} PRODUCTION strategies live",
        }

    @app.get("/api/scanner", response_model=S.ScannerResponse)
    def scanner(request: Request):
        sv = svc(request)
        if not sv.last_scan["rows"]:
            sv.scan(fetch=False)
        return {"generated_at": sv.last_scan["generated_at"], "scan_duration_s": sv.last_scan["duration"],
                "rows": sv.last_scan["rows"]}

    @app.get("/api/signals/active", response_model=S.ActiveSignalsResponse)
    def signals_active(request: Request):
        sv = svc(request)
        act = sorted(sv.ledger.active_signals(), key=lambda s: -s["created_ts"])
        q = [_signal_out(s) for s in act if s["verdict"] == "QUALIFIED"]
        sh = [_signal_out(s) for s in act if s["verdict"] == "SHADOW"]
        return {"qualified": q, "shadow": sh, "message": None if q else NO_TRADE_MESSAGE}

    @app.get("/api/signals/history", response_model=S.SignalHistoryResponse)
    def signals_history(request: Request, limit: int = Query(200, ge=1, le=5000)):
        states = [s for s in svc(request).ledger.signal_states().values() if s["state"] != "ACTIVE"]
        states.sort(key=lambda s: -(s.get("resolution", {}).get("exit_ts") or s["created_ts"]))
        return {"signals": [_signal_out(s) for s in states[:limit]], "total": len(states)}

    @app.get("/api/analytics/performance", response_model=S.PerformanceResponse)
    def performance(request: Request):
        sv = svc(request)
        v = sv.validation or {}
        tiers, cones, equity, rel = [], {}, {}, []
        for t in TIERS:
            s = (v.get("tiers") or {}).get(t.name)
            b = (v.get("baseline") or {}).get(t.name) or {}
            if s:
                post = s.get("posterior") or {}
                pf = s.get("profit_factor")
                tiers.append({"tier": t.name, "reward": t.reward, "target_wr_low": t.wr_low, "target_wr_high": t.wr_high,
                              "n": s["n"], "win_rate": s.get("win_rate"), "calibrated_wr": post.get("mean"),
                              "calibrated_ci": [post["ci_low"], post["ci_high"]] if "ci_low" in post else None,
                              "profit_factor": None if pf in (None, float("inf"), "inf", "Infinity") else pf,
                              "expectancy_r": s.get("expectancy_r"), "max_drawdown_r": s.get("max_drawdown_r"),
                              "mc_dd_p95": (s.get("bootstrap") or {}).get("max_dd_p95"), "brier": s.get("brier"),
                              "base_brier": s.get("base_brier"), "baseline_n": b.get("n", 0),
                              "baseline_expectancy_r": b.get("expectancy_r")})
                cones[t.name] = (s.get("bootstrap") or {}).get("cone", [])
            else:
                tiers.append({"tier": t.name, "reward": t.reward, "target_wr_low": t.wr_low, "target_wr_high": t.wr_high, "n": 0})
                cones[t.name] = []
            for r in (v.get("reliability") or {}).get(t.name, []):
                rel.append({"tier": t.name, **r})
            equity[t.name] = []
            if v.get("run_id"):
                try:
                    tr = sv.store.query_pl("SELECT exit_ts, net_r FROM audit_trades WHERE run_id=? AND tier=? ORDER BY exit_ts",
                                           [v["run_id"], t.name])
                except Exception:
                    tr = None
                if tr is not None and tr.height:
                    cum = tr["net_r"].cum_sum().to_list()
                    ts = tr["exit_ts"].to_list()
                    step = max(1, len(ts) // 400)
                    pts = list(range(0, len(ts), step))
                    if pts[-1] != len(ts) - 1:
                        pts.append(len(ts) - 1)
                    equity[t.name] = [{"ts": int(ts[i]), "cum_r": float(cum[i])} for i in pts]
        live = []
        states = list(sv.ledger.signal_states().values())
        for t in TIERS:
            for verdict in ("QUALIFIED", "SHADOW"):
                ss = [s for s in states if s["tier"] == t.name and s["verdict"] == verdict]
                done = [s for s in ss if s["state"] != "ACTIVE" and (s.get("resolution") or {}).get("realized_r") is not None]
                rs = [s["resolution"]["realized_r"] for s in done]
                wins = sum(1 for s in done if s["state"] == "TP_HIT")
                live.append({"tier": t.name, "verdict": verdict, "resolved": len(done), "wins": wins,
                             "win_rate": wins / len(done) if done else None, "total_r": float(sum(rs)),
                             "expectancy_r": float(sum(rs) / len(rs)) if rs else None,
                             "active": sum(1 for s in ss if s["state"] == "ACTIVE")})
        d = v.get("data") or {}
        return {"audit_run_id": v.get("run_id"), "audit_generated_at": v.get("generated_at"),
                "data_window": f"{d['first']} → {d['last']}" if d else None, "tiers": tiers,
                "strategies": [_strategy_out(sv, s) for s in v.get("strategies", [])], "reliability": rel,
                "cones": cones, "equity": equity, "live": live}

    @app.get("/api/research/strands", response_model=S.ResearchResponse)
    def research(request: Request):
        sv = svc(request)
        votes: dict[str, list[int]] = {}
        for row in sv.last_scan["rows"]:
            for st in row["strands"]:
                votes.setdefault(st["id"], []).append(st["vote"])
        strands = [{**r, "long_votes": sum(1 for x in votes.get(r["id"], []) if x > 0),
                    "short_votes": sum(1 for x in votes.get(r["id"], []) if x < 0)} for r in registry()]
        return {"strands": strands, "families": [f.meta() for f in FAMILIES],
                "strategies": [_strategy_out(sv, s) for s in (sv.validation or {}).get("strategies", [])]}

    @app.get("/api/briefings/daily", response_model=S.BriefingsResponse)
    def briefings(request: Request, limit: int = Query(30, ge=1, le=365)):
        recs = svc(request).ledger.records(kind="BRIEFING", limit=limit, newest_first=True)
        return {"briefings": [{"seq": r["seq"], "ts": r["ts"], "record_hash": r["record_hash"], **r["payload"]} for r in recs]}

    @app.post("/api/admin/action", response_model=S.AdminActionResponse)
    def admin_action(request: Request, body: S.AdminActionRequest, x_admin_token: str | None = Header(default=None)):
        if ADMIN_TOKEN and x_admin_token != ADMIN_TOKEN:
            raise HTTPException(status_code=401, detail="admin token required")
        return svc(request).admin(body.action, body.family)

    @app.get("/api/ledger/verify", response_model=S.LedgerVerifyResponse)
    def ledger_verify(request: Request):
        return svc(request).ledger.verify_chain()

    @app.get("/api/ledger/records", response_model=S.LedgerRecordsResponse)
    def ledger_records(request: Request, limit: int = Query(200, ge=1, le=5000), kind: str | None = None):
        lg = svc(request).ledger
        return {"records": lg.records(kind=kind, limit=limit, newest_first=True), "total": lg.count()}

    @app.get("/api/candles", response_model=S.CandlesResponse)
    def candles(request: Request, symbol: str, interval: str = "1h", limit: int = Query(300, ge=10, le=5000)):
        if symbol not in all_symbols():
            raise HTTPException(status_code=404, detail=f"unknown symbol {symbol}")
        allowed = ("15m", "1h", "4h") if symbol in CRYPTO else ("1h", "4h", "1d")
        if interval not in allowed:
            raise HTTPException(status_code=400, detail=f"interval must be one of {allowed}")
        df = svc(request).store.candles(symbol, interval, limit=limit)
        return {"symbol": symbol, "interval": interval,
                "candles": [{"time": int(r["ts"] // 1000), "open": r["open"], "high": r["high"], "low": r["low"],
                             "close": r["close"], "volume": r["volume"]} for r in df.iter_rows(named=True)]}

    @app.get("/api/stream")
    async def stream(request: Request, limit: int | None = Query(None, ge=1)):
        sv = svc(request)
        q = sv.bus.subscribe()

        async def gen():
            sent = 0
            try:
                hello = {"server_time": datetime.now(timezone.utc).isoformat(), "ledger_length": sv.ledger.count(),
                         "kill_switch": sv.flags.kill_switch}
                yield f"event: hello\ndata: {json.dumps(hello)}\n\n"
                sent += 1
                while limit is None or sent < limit:
                    if await request.is_disconnected():
                        break
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"event: {msg['event']}\ndata: {json.dumps(msg['data'], default=str)}\n\n"
                    except asyncio.TimeoutError:
                        yield f"event: heartbeat\ndata: {json.dumps({'ts': datetime.now(timezone.utc).isoformat()})}\n\n"
                    sent += 1
            finally:
                sv.bus.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="pwa")

    return app


app = create_app()
