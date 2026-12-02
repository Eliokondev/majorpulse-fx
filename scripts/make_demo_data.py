"""Builds the DEMO seed in web/public/data so the UI renders before the first live run.

Every file carries "mode": "demo" and the UI shows a DEMO banner. Nothing here is
a real signal or a real performance record.  Usage: python scripts/make_demo_data.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "public" / "data"
os.environ["MAJORPULSE_DATA_DIR"] = str(OUT)
sys.path.insert(0, str(ROOT))

from engine import config as C  # noqa: E402
from engine import macro_filter as M  # noqa: E402
from engine.run_scan import export_candles  # noqa: E402
from engine.signal_engine import MarketContext, build_features  # noqa: E402
from tests.synthetic import make_market  # noqa: E402

rng = np.random.default_rng(42)
now = pd.Timestamp.now(tz="UTC").floor("15min")
market = make_market(3, seed=11, end=now)
ctx = MarketContext.from_m15(market)
OUT.mkdir(parents=True, exist_ok=True)
feats = {p: build_features(p, ctx) for p in C.PAIRS}
for p, f in feats.items():
    export_candles(p, f)


def demo_signal(pair, strat, direction, tier, entry_type, barrier, conf, size="1.0R", bars_ago=3, float_r=None):
    meta, f = C.PAIRS[pair], feats[pair]
    row = f.iloc[-1 - bars_ago]
    entry = float(row["close"])
    risk = float(row["atr"]) * (7.0 if strat != "A" else 5.0)
    sl = entry - direction * risk
    rr = float(tier.split(":")[1])
    tp = entry + direction * rr * risk
    barrier_px = entry + direction * (rr + 0.35) * risk
    t = f.index[-1 - bars_ago] + pd.Timedelta(minutes=15)
    sess = "LONDON" if 7 <= t.hour < 11 else "NY" if 12 <= t.hour < 17 else "TOKYO"
    prec = 3 if meta.pip == 0.01 else 5
    last = float(f["close"].iloc[-1])
    fr = float_r if float_r is not None else round((last - entry) * direction / risk, 2)
    rec = {
        "pair": pair, "symbol": meta.symbol, "category": meta.category, "strategy": strat,
        "strategy_name": C.STRATEGY_NAMES[strat], "direction": direction, "side": "BUY" if direction > 0 else "SELL",
        "session": sess, "signal_time": t.isoformat(), "entry_type": entry_type,
        "entry": round(entry, prec), "sl": round(sl, prec), "tp": round(tp, prec), "rr": rr, "tier": tier,
        "barrier_price": round(barrier_px, prec),
        "barrier_label": f"{'Unobstructed runway' if rr == 2.0 else 'Runway capped'} to {barrier} {barrier_px:.{prec}f} ({rr + 0.35:.2f}R available)",
        "breakeven_at_1r": rr >= 2.0, "fill_deadline": (t + pd.Timedelta(hours=2)).isoformat(),
        "expiry": (t.normalize() + pd.Timedelta(minutes=C.SESSION_EXPIRY.get(sess, 1260))).isoformat(),
        "tags": {"A": ["Swept Asian Low" if direction > 0 else "Swept Asian High", "MSS + FVG"],
                 "B": [f"H1 ADX {rng.integers(27, 38)}", "EMA20/50 pullback"],
                 "C": [f"H1 ADX {rng.integers(13, 19)} (range)", "BB re-entry"]}[strat]
                + ["DXY aligned" if meta.is_usd else "H4 legs aligned", f"Strength spread {direction * rng.integers(44, 70):+d}"],
        "context": {}, "id": f"demo{pair}{strat}", "sl_pips": round(risk / meta.pip, 1),
        "tp_pips": round(rr * risk / meta.pip, 1), "confidence": conf, "validated_pf": round(1.5 + rng.random() * 0.6, 2),
        "validated_trades": int(rng.integers(34, 71)), "size": size,
        "status": "PENDING" if entry_type == "LIMIT" else "ACTIVE", "fill_time": None if entry_type == "LIMIT" else t.isoformat(),
        "floating_r": None if entry_type == "LIMIT" else fr,
        "floating_pips": None if entry_type == "LIMIT" else round(fr * risk / meta.pip - meta.spread_pips, 1),
        "be_moved": False, "r": None,
    }
    return rec


signals = [
    demo_signal("EURUSD", "A", -1, "1:2.0", "MARKET", "PDL", 66.7, bars_ago=5, float_r=0.62),
    demo_signal("GBPUSD", "B", -1, "1:1.5", "MARKET", "H1 Swing Low", 63.9, size="0.5R CORRELATED", bars_ago=2, float_r=0.18),
    demo_signal("USDJPY", "B", 1, "1:2.0", "MARKET", "H4 Swing High", 64.4, bars_ago=7, float_r=-0.21),
    demo_signal("USDCAD", "C", -1, "1:1.2", "MARKET", "Middle BB (20 SMA)", 69.1, bars_ago=1, float_r=0.05),
    demo_signal("GBPJPY", "A", 1, "1:1.5", "LIMIT", "Asian High", 62.8, bars_ago=1),
]
signals[3]["barrier_label"] = f"Mean-reversion target at Middle BB (20 SMA) {signals[3]['barrier_price']}"

# ---- demo closed history + equity
closed, eq, curve = [], 0.0, []
t0 = now - pd.Timedelta(days=60)
for k in range(46):
    pair = list(C.PAIRS)[k % 10]
    strat = C.PAIRS[pair].strategies[k % len(C.PAIRS[pair].strategies)]
    tier = "1:2.0" if k % 4 == 0 else ("1:1.2" if strat == "C" else "1:1.5")
    rr = float(tier.split(":")[1])
    u = rng.random()
    status, r = ("TP_HIT", rr) if u < 0.62 else ("BE_HIT", 0.0) if (tier == "1:2.0" and u < 0.72) else ("SL_HIT", -1.0)
    r = round(r - rng.uniform(0.04, 0.12), 3)
    t = t0 + pd.Timedelta(hours=int(k * 31 + rng.integers(0, 8)))
    eq += r
    curve.append({"t": t.isoformat(), "r": round(eq, 3)})
    meta = C.PAIRS[pair]
    closed.append({"id": f"demo-c{k}", "pair": pair, "symbol": meta.symbol, "category": meta.category, "strategy": strat,
                   "strategy_name": C.STRATEGY_NAMES[strat], "direction": 1 if k % 3 else -1,
                   "side": "BUY" if k % 3 else "SELL", "tier": tier, "status": status, "r": r,
                   "signal_time": t.isoformat(), "exit_time": (t + pd.Timedelta(hours=3)).isoformat(),
                   "entry": 0, "sl": 0, "tp": 0, "sl_pips": 0, "tp_pips": 0, "barrier_label": "demo", "session": "LONDON"})


def stats(rs):
    a = np.array(rs)
    if not len(a):
        return {"trades": 0, "win_rate": None, "profit_factor": None, "expectancy_r": None, "total_r": 0}
    loss = -a[a <= 0].sum()
    return {"trades": len(a), "win_rate": round(float((a > 0).mean()), 4),
            "profit_factor": round(float(a[a > 0].sum() / loss), 3) if loss else 99.0,
            "expectancy_r": round(float(a.mean()), 4), "total_r": round(float(a.sum()), 3)}


bucket = lambda t: "1:2.0" if t == "1:2.0" else "1:1.2-1.5"
ledger = {"mode": "demo", "signals": signals + closed,
          "stats": {"overall": stats([c["r"] for c in closed]),
                    "by_tier": {b: stats([c["r"] for c in closed if bucket(c["tier"]) == b]) for b in ("1:1.2-1.5", "1:2.0")},
                    "outcomes": {s: sum(1 for c in closed if c["status"] == s) for s in ("TP_HIT", "SL_HIT", "BE_HIT", "EXPIRED")},
                    "open": len(signals)},
          "equity_curve": curve, "updated_at": now.isoformat()}

# ---- demo validation
combos, oos_curve, eq2 = [], [], 0.0
for pair, meta in C.PAIRS.items():
    for strat in meta.strategies:
        wr = float(np.clip(rng.normal(0.61, 0.045), 0.5, 0.71))
        n = int(rng.integers(18, 80))
        pf = round(max(0.8, (wr * (1.5 if strat != "C" else 1.25)) / (1 - wr) * 0.93), 2)
        dd = round(float(rng.uniform(3.5, 10.5)), 2)
        g = dict(walk_forward=n >= 30, monte_carlo=dd <= 8, win_rate_pf=wr >= 0.6 and pf >= 1.45, live_paper=True)
        reasons = ([f"Only {n} OOS trades (< 30)"] if not g["walk_forward"] else []) + \
                  ([f"MC p95 drawdown {dd}% > 8.0%"] if not g["monte_carlo"] else []) + \
                  ([f"OOS WR {wr:.1%} / PF {pf} below 60% / 1.45"] if not g["win_rate_pf"] else [])
        st = "ACTIVE" if all(g.values()) else "QUARANTINED"
        combos.append({"pair": pair, "symbol": meta.symbol, "strategy": strat, "strategy_name": C.STRATEGY_NAMES[strat],
                       "status": st, "reasons": reasons, "gates": g,
                       "oos": {"trades": n, "win_rate": round(wr, 4), "profit_factor": pf, "expectancy_r": round(wr * 1.4 - (1 - wr), 3)},
                       "monte_carlo": {"dd_p50": round(dd * 0.6, 2), "dd_p95": dd, "runs": 1000},
                       "tokyo_enabled": meta.tokyo_candidate and st == "ACTIVE" and wr > 0.64, "live_params": {}})
for k in range(160):
    eq2 += 1.45 if rng.random() < 0.63 else -1.0
    oos_curve.append({"t": (now - pd.Timedelta(days=270) + pd.Timedelta(hours=k * 40)).isoformat(), "r": round(eq2, 2)})
act = [c for c in combos if c["status"] == "ACTIVE"]
validation = {"generated_at": (now - pd.Timedelta(hours=9)).isoformat(), "mode": "demo",
              "protocol": {"train_months": 9, "test_months": 3, "step_months": 3, "mc_runs": 1000, "mc_dd_limit_pct": 8.0,
                           "min_win_rate": 0.6, "min_profit_factor": 1.45, "min_oos_trades": 30,
                           "notes": ["DEMO numbers — replaced by the first real nightly validation run."]},
              "summary": {"active_combos": {"trades": sum(c["oos"]["trades"] for c in act), "win_rate": 0.638, "profit_factor": 1.71,
                                            "expectancy_r": 0.19, "total_r": 41.2},
                          "all_combos": {"trades": sum(c["oos"]["trades"] for c in combos), "win_rate": 0.604, "profit_factor": 1.38,
                                         "expectancy_r": 0.08, "total_r": 30.5},
                          "by_tier": {"1:1.2-1.5": {"trades": 512, "win_rate": 0.642, "expectancy_r": 0.17},
                                      "1:2.0": {"trades": 131, "win_rate": 0.557, "expectancy_r": 0.24}},
                          "n_active": len(act), "n_quarantined": len(combos) - len(act)},
              "equity_curve_oos_all": oos_curve, "equity_curve_oos_active": oos_curve, "combos": combos}

s_last = ctx.strength.dropna().iloc[-1]
hist = ctx.strength.dropna().iloc[-48:]
dx = M.dxy_state(ctx.dxy_h1).iloc[-1]
strength = {"generated_at": now.isoformat(), "mode": "demo", "scores": {k: float(v) for k, v in s_last.items()},
            "ranks": M.strength_ranks(s_last), "history": {c: [float(x) for x in hist[c]] for c in C.CURRENCIES},
            "dxy": {"bias": "BEARISH", "last": round(float(dx["dxy_close"]), 3), "ema50": round(float(dx["dxy_ema50"]), 3), "source": "synthetic"}}
status = {"last_scan": (now - pd.Timedelta(minutes=4)).isoformat(), "ok": True, "mode": "demo",
          "news": {"ok": True, "source": "demo", "upcoming": [
              {"time": (now + pd.Timedelta(hours=2, minutes=40)).isoformat(), "currency": "USD", "title": "ISM Services PMI"},
              {"time": (now + pd.Timedelta(days=1, hours=5)).isoformat(), "currency": "GBP", "title": "BoE Gov Speaks"}]},
          "active_combos": len(act), "total_combos": len(combos), "validation_generated_at": validation["generated_at"], "errors": []}

for name, obj in [("signals", {"generated_at": now.isoformat(), "mode": "demo", "signals": signals,
                               "recent": list(reversed(closed[-12:])), "blocked": [], "scanned": []}),
                  ("paper_ledger", ledger), ("validation_metrics", validation),
                  ("currency_strength", strength), ("status", status)]:
    (OUT / f"{name}.json").write_text(json.dumps(obj, indent=1, default=str))
print("demo seed written to", OUT)
