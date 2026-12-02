"""Autonomous paper-trading ledger: every emitted signal is tracked candle by
candle until TP_HIT / SL_HIT / BE_HIT / EXPIRED (or CANCELLED for unfilled limits)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd

from . import config as C
from .signal_engine import walk_trade
from .data_fetcher import resample
from .validator import _tier_bucket, trade_stats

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
    h1_cache: dict = {}
    for rec in ledger["signals"]:
        if rec["status"] not in OPEN or rec["pair"] not in m15:
            continue
        bars = m15[rec["pair"]]
        if int(rec.get("bar_minutes") or 15) == 60:      # spec v2: H1 trades are walked on H1 bars
            if rec["pair"] not in h1_cache:
                h1_cache[rec["pair"]] = resample(bars, "1h")
            bars = h1_cache[rec["pair"]]
        res = walk_trade(rec, bars)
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
    sts = [s["status"] for s in closed]
    by = lambda key: {k: trade_stats([s["r"] for s in closed if key(s) == k], [s["status"] for s in closed if key(s) == k])
                      for k in {key(s) for s in closed}}
    ledger["stats"] = dict(
        overall=trade_stats(rs, sts),
        by_tier=by(lambda s: _tier_bucket(s["tier"])),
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
