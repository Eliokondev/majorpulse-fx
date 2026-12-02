"""Gate 4: ledger tamper detection, signal lifecycle on real bars, daily briefing, REST and
SSE schema compliance."""
from __future__ import annotations

import asyncio
import json
import sqlite3

import polars as pl
import pytest
from fastapi.testclient import TestClient

from backend.api import ledger as L
from backend.api import schemas as S
from backend.api.main import create_app
from backend.api.scheduler import DeskService, EventBus
from backend.config import DUCKDB_PATH
from backend.data.store import MarketStore


@pytest.fixture(scope="module")
def store():
    assert DUCKDB_PATH.exists()
    s = MarketStore(read_only=True)
    yield s
    s.close()


@pytest.fixture()
def service(store, tmp_path):
    return DeskService(store=store, ledger=L.Ledger(tmp_path / "ledger.sqlite"), fetch=False)


# ------------------------------------------------------------------ ledger
def test_hash_chain_and_tamper_detection(tmp_path):
    lg = L.Ledger(tmp_path / "chain.sqlite")
    for i in range(6):
        lg.append("TEST", {"i": i, "note": "record"}, ref=f"r{i}")
    ok = lg.verify_chain()
    assert ok["ok"] and ok["length"] == 6
    recs = lg.records()
    assert recs[0]["prev_hash"] == L.GENESIS
    for a, b in zip(recs, recs[1:]):
        assert b["prev_hash"] == a["record_hash"]
    assert recs[2]["record_hash"] == L.compute_hash(3, recs[2]["ts"], "TEST", "r2", L.canonical(recs[2]["payload"]), recs[2]["prev_hash"])

    raw = sqlite3.connect(tmp_path / "chain.sqlite")
    with pytest.raises(sqlite3.DatabaseError):
        raw.execute("UPDATE ledger SET payload='{}' WHERE seq=3")
    with pytest.raises(sqlite3.DatabaseError):
        raw.execute("DELETE FROM ledger WHERE seq=3")
    # bypass the guard the way an attacker with file access would
    raw.execute("DROP TRIGGER ledger_no_update")
    raw.execute("""UPDATE ledger SET payload='{"i":99,"note":"record"}' WHERE seq=3""")
    raw.commit()
    bad = lg.verify_chain()
    assert not bad["ok"] and bad["first_bad_seq"] == 3 and "record_hash" in bad["problem"]

    lg2 = L.Ledger(tmp_path / "chain2.sqlite")
    for i in range(4):
        lg2.append("TEST", {"i": i})
    raw2 = sqlite3.connect(tmp_path / "chain2.sqlite")
    raw2.execute("DROP TRIGGER ledger_no_delete")
    raw2.execute("DELETE FROM ledger WHERE seq=2")
    raw2.commit()
    gap = lg2.verify_chain()
    assert not gap["ok"] and gap["first_bad_seq"] == 3


# ------------------------------------------------------------------ lifecycle
def _signal(store, bars_back: int, up: float, down: float, hold_hours: int = 24, direction: str = "LONG") -> dict:
    h1 = store.candles("BTC", "1h")
    bar = h1.row(h1.height - 1 - bars_back, named=True)
    entry = bar["close"]
    d = 1 if direction == "LONG" else -1
    stop, target = entry - d * entry * down, entry + d * entry * up
    sid = f"BTC|TEST|1:1|{bar['ts']}|{up}|{down}|{direction}"
    return {"id": sid, "symbol": "BTC", "display": "BTC-PERP", "asset_class": "crypto", "family": "F1",
            "family_name": "Trend Pullback", "tier": "1:1", "reward": up / down, "direction": direction,
            "verdict": "SHADOW", "strategy_status": "EXPERIMENTAL", "entry": entry, "stop": stop, "target": target,
            "probability": None, "calibrated_wr": None, "expectancy_r": None, "cost_r": 0.0006 / down,
            "regime": None, "contradiction": 0.0, "signal_bar_ts": bar["ts"], "signal_close_ts": bar["close_ts"],
            "created_ts": bar["close_ts"] + 1, "expires_ts": bar["close_ts"] + 1 + hold_hours * 3_600_000, "stages": []}


def _expected(store, sig: dict, now_ms: int) -> str:
    bars = store.candles("BTC", "15m").filter((pl.col("ts") > sig["signal_close_ts"]) & (pl.col("close_ts") <= now_ms))
    d = 1 if sig["direction"] == "LONG" else -1
    for b in bars.iter_rows(named=True):
        if b["close_ts"] >= sig["expires_ts"]:
            break
        if (b["low"] <= sig["stop"]) if d == 1 else (b["high"] >= sig["stop"]):
            return "SL_HIT"
        if (b["high"] >= sig["target"]) if d == 1 else (b["low"] <= sig["target"]):
            return "TP_HIT"
    return "EXPIRED" if now_ms >= sig["expires_ts"] else "ACTIVE"


def test_signal_lifecycle_transitions_on_real_bars(service, store):
    now_ms = store.last_close_ts("BTC", "15m")
    sigs = [
        _signal(store, 100, 0.004, 0.004),                     # tight: resolves quickly
        _signal(store, 100, 0.004, 0.004, direction="SHORT"),
        _signal(store, 200, 0.5, 0.5, hold_hours=24),          # unreachable levels: expires
        _signal(store, 0, 0.01, 0.01),                          # newest bar: stays active
    ]
    for s in sigs:
        service.ledger.append(L.SIGNAL_OPENED, s, ref=s["id"])
    resolved = {r["id"]: r for r in service.resolve_signals(now_ms=now_ms)}
    states = service.ledger.signal_states()
    seen = set()
    for s in sigs:
        exp = _expected(store, s, now_ms)
        assert states[s["id"]]["state"] == exp, s["id"]
        seen.add(exp)
        if exp != "ACTIVE":
            r = resolved[s["id"]]
            if exp == "TP_HIT":
                assert r["realized_r"] == pytest.approx(s["reward"] - s["cost_r"])
            if exp == "SL_HIT":
                assert r["realized_r"] <= -1 - s["cost_r"] + 1e-9
    assert "EXPIRED" in seen and "ACTIVE" in seen and ({"TP_HIT", "SL_HIT"} & seen)
    # resolution is append-only and idempotent
    n = service.ledger.count()
    assert service.resolve_signals(now_ms=now_ms) == []
    assert service.ledger.count() == n
    assert service.ledger.verify_chain()["ok"]


def test_daily_briefing_creation(service):
    b = service.make_briefing()
    recs = service.ledger.records(kind=L.BRIEFING)
    assert len(recs) == 1 and recs[0]["seq"] == b["seq"]
    assert b["headline"] and {"Market regimes", "Validation gates", "Feeds", "Ledger"} <= set(b["sections"])
    assert any(":" in line for line in b["sections"]["Market regimes"])


# ------------------------------------------------------------------ REST + SSE
def test_rest_endpoints_match_schemas(service):
    app = create_app(service=service, start_scheduler=False)
    with TestClient(app) as client:
        checks = [
            ("/api/health", S.HealthResponse), ("/api/scanner", S.ScannerResponse),
            ("/api/signals/active", S.ActiveSignalsResponse), ("/api/signals/history", S.SignalHistoryResponse),
            ("/api/analytics/performance", S.PerformanceResponse), ("/api/research/strands", S.ResearchResponse),
            ("/api/briefings/daily", S.BriefingsResponse), ("/api/ledger/verify", S.LedgerVerifyResponse),
            ("/api/ledger/records", S.LedgerRecordsResponse), ("/api/candles?symbol=ETH&interval=1h&limit=50", S.CandlesResponse),
            ("/api/candles?symbol=%5EGSPC&interval=1d&limit=20", S.CandlesResponse),
        ]
        for path, model in checks:
            r = client.get(path)
            assert r.status_code == 200, (path, r.text[:300])
            model.model_validate(r.json())
        scan = client.get("/api/scanner").json()
        assert len(scan["rows"]) == 25
        assert sum(1 for row in scan["rows"] if row["price"] is not None) >= 20
        active = client.get("/api/signals/active").json()
        if not active["qualified"]:
            assert active["message"].startswith("NO QUALIFIED TRADE")
        r = client.post("/api/admin/action", json={"action": "kill_switch_on"})
        assert r.status_code == 200 and r.json()["ok"]
        assert client.get("/api/health").json()["kill_switch"] is True
        client.post("/api/admin/action", json={"action": "kill_switch_off"})
        assert client.post("/api/admin/action", json={"action": "disable_strategy", "family": "F9"}).json()["ok"] is False
        assert client.post("/api/admin/action", json={"action": "explode"}).status_code == 422
        assert client.get("/api/candles?symbol=NOPE").status_code == 404
        perf = client.get("/api/analytics/performance").json()
        assert [t["tier"] for t in perf["tiers"]] == ["1:1", "1:1.5", "1:2"]
        with client.stream("GET", "/api/stream?limit=1") as resp:
            assert resp.headers["content-type"].startswith("text/event-stream")
            body = "".join(resp.iter_text())
        assert body.startswith("event: hello\ndata: ")
        json.loads(body.split("data: ", 1)[1].strip())
        verify = client.get("/api/ledger/verify").json()
        assert verify["ok"] and verify["length"] >= 3


def test_event_bus_delivers_in_order():
    async def run():
        bus = EventBus()
        bus.loop = asyncio.get_running_loop()
        q = bus.subscribe()
        bus.publish("signal", {"n": 1})
        bus.publish("resolution", {"n": 2})
        await asyncio.sleep(0)
        a, b = await q.get(), await q.get()
        return a, b
    a, b = asyncio.run(run())
    assert (a["event"], b["event"]) == ("signal", "resolution") and b["data"]["n"] == 2
