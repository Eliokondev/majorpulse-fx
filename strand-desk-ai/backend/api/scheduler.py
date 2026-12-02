"""Desk service and autonomous scheduler.

Every 5 minutes: refresh data (crypto every run, Yahoo instruments at most every 15
minutes) -> resolve ACTIVE signals to TP_HIT / SL_HIT / EXPIRED on stored bars -> evaluate
the latest closed 1h bar of every instrument through the five-stage gate -> append
QUALIFIED and SHADOW signals to the ledger -> push events over SSE. At 00:00 UTC a daily
briefing is written to the ledger (and sent to Telegram if TELEGRAM_BOT_TOKEN is set).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

import httpx
import polars as pl
from apscheduler.schedulers.background import BackgroundScheduler

from backend.config import (
    CRYPTO, DECISION_INTERVAL, INTERVAL_SECONDS, NO_TRADE_MESSAGE, ROUND_TRIP_COST, SCAN_INTERVAL_MINUTES, STORAGE_DIR,
    TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TIERS, WALK_FORWARD, RuntimeFlags, all_symbols, asset_class, display_name,
)
from backend.data.store import MarketStore, run_ingest
from backend.engine.calibration import TierCalibrator
from backend.engine.decision import QUALIFIED, SHADOW, evaluate, pair_correlation
from backend.engine.engines import ENGINE_TELEMETRY, build_frames, live_orderflow
from backend.engine.strands import LIVE_ONLY, STRANDS, STRAND_COLS, add_strands, live_strand_votes
from backend.engine.strategies import FAMILY_BY_CODE, generate_candidates, model_matrix, route
from backend.api import ledger as L
from backend.validation.run_audit import MODELS_DIR, STATUS_PATH, tier_slug

RUNTIME_PATH = STORAGE_DIR / "runtime.json"
LIVE_LOOKBACK_DAYS = 90
MACRO_REFRESH_SECONDS = 15 * 60
HOUR_MS = 3_600_000


def _iso(ms: int | float | None) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _clean(v):
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return None
    return v


class EventBus:
    """Fan-out of server-sent events from worker threads to asyncio subscribers."""

    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self._subs: set[asyncio.Queue] = set()
        self._lock = threading.Lock()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    def publish(self, event: str, data: dict) -> None:
        msg = {"event": event, "data": data, "ts": int(time.time() * 1000)}
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            if self.loop is not None and self.loop.is_running():
                self.loop.call_soon_threadsafe(self._put, q, msg)
            else:
                self._put(q, msg)

    @staticmethod
    def _put(q: asyncio.Queue, msg: dict) -> None:
        if q.full():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        q.put_nowait(msg)


class DeskService:
    def __init__(self, store: MarketStore | None = None, ledger: L.Ledger | None = None, fetch: bool = True):
        self.store = store or MarketStore()
        self.ledger = ledger or L.Ledger()
        self.fetch = fetch
        self.bus = EventBus()
        self.flags = RuntimeFlags()
        self.started_at = datetime.now(timezone.utc)
        self.scan_lock = threading.Lock()
        self.scheduler: BackgroundScheduler | None = None
        self.jobs: dict[str, dict] = {}
        self.last_scan: dict = {"rows": [], "generated_at": None, "duration": None}
        self.frames: dict[str, pl.DataFrame] = {}
        self._last_macro_refresh = 0.0
        self._last_scan_hour: int | None = None
        self.validation: dict | None = None
        self.models: dict[str, TierCalibrator] = {}
        self._load_runtime()
        self.load_validation()

    # ------------------------------------------------------------------ state
    def _load_runtime(self) -> None:
        if RUNTIME_PATH.exists():
            try:
                d = json.loads(RUNTIME_PATH.read_text())
                self.flags = RuntimeFlags(bool(d.get("kill_switch")), set(d.get("disabled_strategies", [])))
            except Exception:
                self.flags = RuntimeFlags()

    def _save_runtime(self) -> None:
        RUNTIME_PATH.write_text(json.dumps({"kill_switch": self.flags.kill_switch,
                                            "disabled_strategies": sorted(self.flags.disabled_strategies)}))

    def load_validation(self) -> None:
        self.validation, self.models = None, {}
        if STATUS_PATH.exists():
            raw = STATUS_PATH.read_text()
            self.validation = json.loads(raw)
            digest = hashlib.sha256(raw.encode()).hexdigest()
            run_id = self.validation["run_id"]
            if not any(r["ref"] == run_id for r in self.ledger.records(kind=L.AUDIT)):
                self.ledger.append(L.AUDIT, {
                    "run_id": run_id, "commit": self.validation.get("commit"), "status_sha256": digest,
                    "production": [f"{s['family']} {s['tier']}" for s in self.validation["strategies"] if s["status"] == "PRODUCTION"],
                    "experimental": [f"{s['family']} {s['tier']}" for s in self.validation["strategies"] if s["status"] == "EXPERIMENTAL"],
                }, ref=run_id)
        for t in TIERS:
            p = MODELS_DIR / f"tier_{tier_slug(t.name)}.json"
            if p.exists():
                try:
                    self.models[t.name] = TierCalibrator.load(p)
                except Exception:
                    traceback.print_exc()

    def strategy_status(self, family: str, tier: str) -> dict | None:
        if not self.validation:
            return None
        for s in self.validation["strategies"]:
            if s["family"] == family and s["tier"] == tier:
                return s
        return None

    def production_count(self) -> int:
        if not self.validation:
            return 0
        return sum(1 for s in self.validation["strategies"] if s["status"] == "PRODUCTION")

    # ------------------------------------------------------------------ scheduler
    def _run_job(self, job_id: str, fn) -> None:
        info = self.jobs.setdefault(job_id, {"runs": 0})
        t0 = time.time()
        info["last_run"] = _iso(t0 * 1000)
        try:
            fn()
            info["last_error"] = None
        except Exception as exc:
            info["last_error"] = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
        info["last_duration_s"] = round(time.time() - t0, 2)
        info["runs"] += 1

    def start(self) -> None:
        if self.scheduler is not None:
            return
        self.scheduler = BackgroundScheduler(timezone="UTC", job_defaults={"coalesce": True, "max_instances": 1})
        self.scheduler.add_job(lambda: self._run_job("scan", self.scan), "interval", minutes=SCAN_INTERVAL_MINUTES,
                               id="scan", next_run_time=datetime.now(timezone.utc) + timedelta(seconds=3))
        self.scheduler.add_job(lambda: self._run_job("daily_briefing", self.make_briefing), "cron", hour=0, minute=0, id="daily_briefing")
        self.scheduler.start()

    def stop(self) -> None:
        if self.scheduler is not None:
            self.scheduler.shutdown(wait=False)
            self.scheduler = None

    def job_statuses(self) -> list[dict]:
        out = []
        for jid in ("scan", "daily_briefing"):
            info = dict(self.jobs.get(jid, {"runs": 0}))
            job = self.scheduler.get_job(jid) if self.scheduler else None
            info["id"] = jid
            info["next_run"] = job.next_run_time.strftime("%Y-%m-%d %H:%M:%S UTC") if job and job.next_run_time else None
            out.append(info)
        return out

    # ------------------------------------------------------------------ scan cycle
    def refresh_data(self) -> None:
        if not self.fetch:
            return
        now = time.time()
        syms = list(CRYPTO)
        if now - self._last_macro_refresh >= MACRO_REFRESH_SECONDS:
            syms = all_symbols()
            self._last_macro_refresh = now
        run_ingest(self.store, incremental=True, symbols=syms, log=lambda *_: None)

    def build_live_frames(self) -> dict[str, pl.DataFrame]:
        since = int(time.time() * 1000) - LIVE_LOOKBACK_DAYS * 86_400_000
        frames = build_frames(self.store, all_symbols(), since_ms=since)
        return {s: add_strands(f) for s, f in frames.items()}

    def scan(self, fetch: bool | None = None) -> dict:
        with self.scan_lock:
            t0 = time.time()
            if fetch if fetch is not None else self.fetch:
                self.refresh_data()
            self.frames = self.build_live_frames()
            resolved = self.resolve_signals()
            feeds = self.store.feed_statuses()
            rows, opened = [], []
            active = self.ledger.active_signals()
            for sym in all_symbols():
                row, new = self._scan_symbol(sym, feeds[sym], active)
                rows.append(row)
                opened.extend(new)
                active.extend(new)
            dur = round(time.time() - t0, 2)
            self.last_scan = {"rows": rows, "generated_at": _iso(time.time() * 1000), "duration": dur}
            hour = int(time.time() * 1000) // HOUR_MS
            if hour != self._last_scan_hour:
                self._last_scan_hour = hour
                qualified = [s for s in opened if s["verdict"] == QUALIFIED]
                self.ledger.append(L.SCAN, {
                    "instruments": len(rows), "stale": [r["symbol"] for r in rows if r["feed"]["status"] == "STALE_FEED"],
                    "regimes": {r["symbol"]: r["regime"] for r in rows},
                    "opened": [s["id"] for s in opened], "resolved": [r["id"] for r in resolved],
                    "message": None if qualified or self._has_active_qualified() else NO_TRADE_MESSAGE,
                }, ref=f"scan-{hour}")
            self.bus.publish("scan", {"generated_at": self.last_scan["generated_at"], "duration": dur,
                                      "opened": len(opened), "resolved": len(resolved)})
            return self.last_scan

    def _has_active_qualified(self) -> bool:
        return any(s["verdict"] == QUALIFIED for s in self.ledger.active_signals())

    def _scan_symbol(self, sym: str, feed: dict, active: list[dict]) -> tuple[dict, list[dict]]:
        f = self.frames.get(sym)
        feed_out = {**feed, "symbol": sym, "last_close_ts": self.store.last_close_ts(sym, feed["interval"])}
        row = {"symbol": sym, "display": display_name(sym), "asset_class": asset_class(sym),
               "mode": "CRYPTO_LIVE" if sym in CRYPTO else "HTF_SESSION_MODE", "price": None, "change_24h_pct": None,
               "bar_ts": None, "feed": feed_out, "regime": None, "engines": {}, "strands": [], "routed_families": [],
               "candidates": []}
        if f is None or f.height == 0:
            return row, []
        last = f.row(-1, named=True)
        row.update(price=last["close"], bar_ts=last["ts"], regime=last["regime"], routed_families=route(last["regime"]))
        day_ago = f.filter(pl.col("ts") <= last["ts"] - 24 * HOUR_MS)
        if day_ago.height:
            row["change_24h_pct"] = (last["close"] / day_ago["close"][-1] - 1) * 100
        engines = {k: {c: _clean(last.get(c)) for c in cols} for k, cols in ENGINE_TELEMETRY.items()}
        live_votes = {}
        if sym in CRYPTO:
            of = live_orderflow(self.store.latest_l2(sym), self.store.ctx_history(sym, 200), last["close"])
            med = self.store.query_pl("SELECT median(spread_bps) m FROM l2_snapshots WHERE symbol=?", [sym])["m"][0]
            engines["E2_order_flow"].update({k: _clean(of[k]) for k in ("l2_imbalance", "microprice_skew_bps", "spread_bps")})
            engines["E4_open_interest"] = {"oi_quadrant": of["oi_quadrant"], "oi_change_pct": _clean(of["oi_change_pct"])}
            live_votes = live_strand_votes(of, med)
        else:
            engines["E3_funding"] = {"status": "N/A"}
            engines["E4_open_interest"] = {"status": "N/A"}
        row["engines"] = engines
        row["strands"] = ([{"id": s.id, "name": s.name, "vote": int(last[c]), "validated": True} for (s, _), c in zip(STRANDS, STRAND_COLS)]
                          + [{"id": s.id, "name": s.name, "vote": int(live_votes.get(s.id, 0)), "validated": False} for s in LIVE_ONLY])
        cands = generate_candidates(f, only_last=True)
        new_signals: list[dict] = []
        if cands.height == 0:
            return row, new_signals
        x = model_matrix(cands).to_numpy()
        for i, cand in enumerate(cands.iter_rows(named=True)):
            for tier in TIERS:
                model = self.models.get(tier.name)
                p = float(model.predict(x[i:i + 1])[0]) if model else None
                threshold = model.threshold if model else 1.01
                status = self.strategy_status(cand["family"], tier.name)
                corrs = {}
                for s in active:
                    if s["verdict"] == QUALIFIED and s["symbol"] != sym:
                        corrs[s["symbol"]] = pair_correlation(f, self.frames.get(s["symbol"], pl.DataFrame()))
                dec = evaluate(cand, tier.name, p, threshold, status, feed, self.flags, corrs)
                row["candidates"].append({
                    "family": cand["family"], "family_name": FAMILY_BY_CODE[cand["family"]].name, "tier": tier.name,
                    "direction": "LONG" if dec.direction == 1 else "SHORT", "verdict": dec.verdict,
                    "strategy_status": (status or {}).get("status", "UNVALIDATED"), "probability": dec.probability,
                    "expectancy_r": dec.expectancy_r, "entry": dec.entry, "stop": dec.stop, "target": dec.target,
                    "stages": [s.as_dict() for s in dec.stages],
                })
                if dec.verdict not in (QUALIFIED, SHADOW):
                    continue
                sig_id = f"{sym}|{cand['family']}|{tier.name}|{cand['ts']}"
                if self.ledger.records(kind=L.SIGNAL_OPENED, ref=sig_id):
                    continue
                if any(a["symbol"] == sym and a["family"] == cand["family"] and a["tier"] == tier.name for a in active):
                    continue  # one open trade per (instrument, family, tier), as in validation
                sig = {
                    "id": sig_id, "symbol": sym, "display": display_name(sym), "asset_class": asset_class(sym),
                    "family": cand["family"], "family_name": FAMILY_BY_CODE[cand["family"]].name, "tier": tier.name,
                    "reward": tier.reward, "direction": "LONG" if dec.direction == 1 else "SHORT", "verdict": dec.verdict,
                    "strategy_status": (status or {}).get("status", "UNVALIDATED"), "entry": dec.entry, "stop": dec.stop,
                    "target": dec.target, "probability": dec.probability,
                    "calibrated_wr": (status or {}).get("posterior", {}).get("mean"), "expectancy_r": dec.expectancy_r,
                    "cost_r": dec.cost_r, "regime": cand["regime"], "contradiction": float(cand["contradiction"]),
                    "signal_bar_ts": int(cand["ts"]), "signal_close_ts": int(cand["close_ts"]),
                    "created_ts": int(time.time() * 1000),
                    "expires_ts": int(cand["close_ts"]) + 1 + WALK_FORWARD.max_hold_bars * INTERVAL_SECONDS[DECISION_INTERVAL] * 1000,
                    "stages": [s.as_dict() for s in dec.stages],
                }
                rec = self.ledger.append(L.SIGNAL_OPENED, sig, ref=sig_id)
                sig.update(state="ACTIVE", opened_hash=rec["record_hash"])
                new_signals.append(sig)
                self.bus.publish("signal", sig)
                if dec.verdict == QUALIFIED:
                    self.notify(f"STRAND DESK {sig['direction']} {sig['display']} {tier.name} ({sig['family_name']})\n"
                                f"entry {sig['entry']:.6g} stop {sig['stop']:.6g} target {sig['target']:.6g}\n"
                                f"p={dec.probability:.3f} E={dec.expectancy_r:+.3f}R")
        return row, new_signals

    # ------------------------------------------------------------------ resolution
    def resolve_signals(self, now_ms: int | None = None) -> list[dict]:
        now_ms = now_ms or int(time.time() * 1000)
        out = []
        for sig in self.ledger.active_signals():
            res = self.resolve_one(sig, now_ms)
            if res is None:
                continue
            rec = self.ledger.append(L.SIGNAL_RESOLVED, res, ref=sig["id"])
            res["record_hash"] = rec["record_hash"]
            out.append({"id": sig["id"], **res})
            self.bus.publish("resolution", {"id": sig["id"], **res})
        return out

    def resolve_one(self, sig: dict, now_ms: int) -> dict | None:
        """Walk stored bars after the signal bar. Stop and target in one bar = SL_HIT."""
        interval = "15m" if sig["symbol"] in CRYPTO else "1h"
        bars = self.store.candles(sig["symbol"], interval, since_ms=sig["signal_close_ts"] + 1)
        bars = bars.filter((pl.col("ts") > sig["signal_close_ts"]) & (pl.col("close_ts") <= now_ms))
        d = 1 if sig["direction"] == "LONG" else -1
        entry, stop, target = sig["entry"], sig["stop"], sig["target"]
        risk = abs(entry - stop)
        last_inside = None
        for b in bars.iter_rows(named=True):
            if b["close_ts"] >= sig["expires_ts"]:
                break
            last_inside = b
            sl_hit = b["low"] <= stop if d == 1 else b["high"] >= stop
            tp_hit = b["high"] >= target if d == 1 else b["low"] <= target
            if sl_hit:
                gap = (b["open"] < stop) if d == 1 else (b["open"] > stop)
                px = b["open"] if gap else stop
                return self._resolution("SL_HIT", px, b["close_ts"], d, entry, risk, sig["cost_r"])
            if tp_hit:
                return self._resolution("TP_HIT", target, b["close_ts"], d, entry, risk, sig["cost_r"])
        if now_ms >= sig["expires_ts"]:
            if last_inside is None:
                return {"state": "EXPIRED", "exit_price": None, "exit_ts": sig["expires_ts"], "realized_r": None,
                        "note": "no bars stored before expiry (feed gap)"}
            return self._resolution("EXPIRED", last_inside["close"], last_inside["close_ts"], d, entry, risk, sig["cost_r"])
        return None

    @staticmethod
    def _resolution(state: str, px: float, ts: int, d: int, entry: float, risk: float, cost_r: float) -> dict:
        return {"state": state, "exit_price": px, "exit_ts": int(ts), "realized_r": d * (px - entry) / risk - cost_r}

    # ------------------------------------------------------------------ briefing / admin / notify
    def make_briefing(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        if not self.last_scan["rows"]:
            self.frames = self.build_live_frames()
            feeds = self.store.feed_statuses()
            self.last_scan["rows"] = [self._scan_symbol(s, feeds[s], [])[0] for s in all_symbols()]
        rows = self.last_scan["rows"]
        since = int((now - timedelta(days=1)).timestamp() * 1000)
        states = self.ledger.signal_states()
        opened = [s for s in states.values() if s["created_ts"] >= since]
        resolved = [s for s in states.values() if s.get("resolution") and (s["resolution"].get("exit_ts") or 0) >= since]
        regimes: dict[str, list[str]] = {}
        for r in rows:
            if r["regime"]:
                regimes.setdefault(r["regime"], []).append(r["display"])
        prod = [f"{s['family']} {s['tier']}" for s in (self.validation or {}).get("strategies", []) if s["status"] == "PRODUCTION"]
        exp = [f"{s['family']} {s['tier']}" for s in (self.validation or {}).get("strategies", []) if s["status"] == "EXPERIMENTAL"]
        verify = self.ledger.verify_chain()
        q_open = [s for s in opened if s["verdict"] == QUALIFIED]
        headline = (f"{len(q_open)} qualified signal(s) in the last 24h" if q_open else NO_TRADE_MESSAGE)
        sections = {
            "Market regimes": [f"{k}: {', '.join(v)}" for k, v in sorted(regimes.items())],
            "Signals, last 24h": ([f"{s['verdict']} {s['direction']} {s['display']} {s['tier']} {s['family_name']} "
                                   f"entry {s['entry']:.6g}" for s in opened] or ["none opened"])
                                 + [f"resolved {s['display']} {s['tier']}: {s['state']} {s['resolution'].get('realized_r') or 0:+.2f}R"
                                    for s in resolved],
            "Validation gates": [f"PRODUCTION: {', '.join(prod) if prod else 'none'}",
                                 f"EXPERIMENTAL (shadow-tracked): {', '.join(exp) if exp else 'none'}",
                                 f"audit run {(self.validation or {}).get('run_id', 'missing')}"],
            "Feeds": [f"STALE_FEED: {', '.join(r['display'] for r in rows if r['feed']['status'] == 'STALE_FEED') or 'none'}",
                      f"market closed: {', '.join(r['display'] for r in rows if r['feed']['status'] == 'MARKET_CLOSED') or 'none'}"],
            "Ledger": [f"{verify['length']} records, chain {'verified' if verify['ok'] else 'BROKEN at ' + str(verify['first_bad_seq'])}",
                       f"head {verify['head_hash'][:16]}…"],
        }
        payload = {"date": now.strftime("%Y-%m-%d"), "headline": headline, "sections": sections}
        rec = self.ledger.append(L.BRIEFING, payload, ref=f"briefing-{payload['date']}-{int(now.timestamp())}")
        self.bus.publish("briefing", {"seq": rec["seq"], **payload})
        self.notify(f"STRAND DESK daily briefing {payload['date']}\n{headline}")
        return {"seq": rec["seq"], "ts": rec["ts"], "record_hash": rec["record_hash"], **payload}

    def admin(self, action: str, family: str | None) -> dict:
        if action in ("disable_strategy", "enable_strategy") and family not in FAMILY_BY_CODE:
            return {"ok": False, "action": action, "detail": f"unknown family {family!r}", "ledger_seq": None}
        detail = ""
        if action == "kill_switch_on":
            self.flags.kill_switch, detail = True, "kill switch ON: no new signals will qualify"
        elif action == "kill_switch_off":
            self.flags.kill_switch, detail = False, "kill switch OFF"
        elif action == "disable_strategy":
            self.flags.disabled_strategies.add(family); detail = f"{family} disabled"
        elif action == "enable_strategy":
            self.flags.disabled_strategies.discard(family); detail = f"{family} enabled"
        elif action == "scan_now":
            threading.Thread(target=lambda: self._run_job("scan", self.scan), daemon=True).start()
            detail = "scan started"
        elif action == "briefing_now":
            b = self.make_briefing(); detail = f"briefing #{b['seq']} written"
        self._save_runtime()
        rec = self.ledger.append(L.ADMIN, {"action": action, "family": family, "detail": detail,
                                           "kill_switch": self.flags.kill_switch,
                                           "disabled": sorted(self.flags.disabled_strategies)})
        self.bus.publish("admin", {"action": action, "detail": detail})
        return {"ok": True, "action": action, "detail": detail, "ledger_seq": rec["seq"]}

    def notify(self, text: str) -> None:
        if not (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID):
            return
        try:
            httpx.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
                       json={"chat_id": TELEGRAM_CHAT_ID, "text": text}, timeout=10)
        except Exception:
            pass

    def cost_r_for(self, symbol: str, entry: float, stop: float) -> float:
        return ROUND_TRIP_COST[asset_class(symbol)] * entry / abs(entry - stop)
