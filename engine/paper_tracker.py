"""Autonomous paper-trading ledger: every emitted signal is tracked candle by
candle until TP_HIT / SL_HIT / BE_HIT / EXPIRED (or CANCELLED for unfilled limits)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from . import config as C
from .signal_engine import walk_trade
from .validator import trade_stats

OPEN = ("PENDING", "ACTIVE")
CLOSED = ("TP_HIT", "SL_HIT", "BE_HIT", "EXPIRED")


def load_ledger() -> dict:
    if C.PATHS.ledger.exists():
        led = json.loads(C.PATHS.ledger.read_text())
        if led.get("mode") == "live":
            return led
    return {"mode": "live", "signals": [], "stats": {}, "equity_curve": []}


def add_signals(ledger: dict, signals: list[dict]) -> int:
    known = {s["id"] for s in ledger["signals"]}
    added = 0
    for s in signals:
        if s["id"] in known:
            continue
        rec = dict(s)
        rec.update(status="PENDING" if s["entry_type"] == "LIMIT" else "ACTIVE",
                   r=None, exit=None, exit_time=None, fill_time=None if s["entry_type"] == "LIMIT" else s["signal_time"],
                   floating_r=0.0, be_moved=False, current_sl=s["sl"])
        ledger["signals"].append(rec)
        added += 1
    return added


def update(ledger: dict, m15: dict[str, pd.DataFrame]) -> None:
    for rec in ledger["signals"]:
        if rec["status"] not in OPEN or rec["pair"] not in m15:
            continue
        res = walk_trade(rec, m15[rec["pair"]])
        rec["status"] = res["status"]
        rec["fill_time"] = res.get("fill_time") or rec.get("fill_time")
        if res["status"] in CLOSED or res["status"] == "CANCELLED":
            rec.update(r=res["r"], exit=res["exit"], exit_time=res["exit_time"], floating_r=None)
        else:
            rec["floating_r"] = res.get("floating_r", 0.0)
            rec["last_price"] = res.get("last_price")
            rec["be_moved"] = res.get("be_moved", False)
            rec["current_sl"] = res.get("stop", rec["sl"])
            if rec.get("last_price") is not None:
                meta = C.PAIRS[rec["pair"]]
                rec["floating_pips"] = round((rec["last_price"] - rec["entry"]) * rec["direction"] / meta.pip
                                             - meta.spread_pips, 1)
    recompute_stats(ledger)


def recompute_stats(ledger: dict) -> None:
    closed = sorted([s for s in ledger["signals"] if s["status"] in CLOSED], key=lambda s: s["exit_time"])
    rs = [s["r"] for s in closed]
    by = lambda key: {k: trade_stats([s["r"] for s in closed if key(s) == k]) for k in {key(s) for s in closed}}
    ledger["stats"] = dict(
        overall=trade_stats(rs),
        by_tier=by(lambda s: "1:2.0" if s["tier"] == "1:2.0" else "1:0.8-1.5"),
        by_strategy=by(lambda s: s["strategy"]),
        by_combo=by(lambda s: f"{s['pair']}:{s['strategy']}"),
        outcomes={k: sum(1 for s in closed if s["status"] == k) for k in CLOSED},
        open=sum(1 for s in ledger["signals"] if s["status"] in OPEN),
    )
    eq, curve = 0.0, []
    for s in closed:
        eq += s["r"]
        curve.append(dict(t=s["exit_time"], r=round(eq, 3)))
    ledger["equity_curve"] = curve
    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()


def live_by_combo(ledger: dict) -> dict:
    return ledger.get("stats", {}).get("by_combo", {})


def save_ledger(ledger: dict) -> None:
    C.PATHS.ledger.parent.mkdir(parents=True, exist_ok=True)
    # Keep the file small: closed trades older than 180 days are summarised away.
    cutoff = (pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=180)).isoformat()
    ledger["signals"] = [s for s in ledger["signals"] if s["status"] in OPEN or (s.get("exit_time") or s["signal_time"]) >= cutoff]
    C.PATHS.ledger.write_text(json.dumps(ledger, indent=1, default=str))
