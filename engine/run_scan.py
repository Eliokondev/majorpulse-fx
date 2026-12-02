"""Live scan (GitHub Actions, every 15 min). Usage: python -m engine.run_scan"""
from __future__ import annotations

import json
import logging
import sys
import traceback
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import config as C
from . import data_fetcher as D
from . import indicators as I
from . import macro_filter as M
from . import paper_tracker as P
from .signal_engine import (MarketContext, apply_portfolio_rules, build_features, generate_setups,
                            news_blocked, session_of)
from .validator import combo_status, load_validation

log = logging.getLogger("majorpulse.scan")
LOOKBACK_BARS = 8              # re-check the last 2h of closed candles (cron can run late)
MARKET_MAX_AGE = pd.Timedelta(minutes=45)


def _write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, default=str))


def _r(x, n=5):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


def export_candles(pair: str, feats: pd.DataFrame, n: int = 300, suffix: str = "") -> None:
    meta = C.PAIRS[pair]
    prec = 3 if meta.pip == 0.01 else 5
    f = feats.iloc[-n:]
    rows = []
    for ts, r in f.iterrows():
        rows.append([int(ts.timestamp()), *(round(float(r[k]), prec) for k in ("open", "high", "low", "close")),
                     _r(r["ema20"], prec), _r(r["ema50"], prec), _r(r["bb_up"], prec), _r(r["bb_mid"], prec),
                     _r(r["bb_lo"], prec)])
    last = feats.iloc[-1]
    _write(C.PATHS.candles_dir / f"{pair}{suffix}.json", {
        "pair": pair, "symbol": meta.symbol, "tf": feats.attrs.get("tf", "M15"),
        "columns": ["t", "o", "h", "l", "c", "ema20", "ema50", "bb_up", "bb_mid", "bb_lo"], "rows": rows,
        "levels": {"asian_high": _r(last["asian_high"], prec), "asian_low": _r(last["asian_low"], prec),
                   "pdh": _r(last["pdh"], prec), "pdl": _r(last["pdl"], prec)},
    })


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    now = pd.Timestamp.now(tz="UTC")
    errors, sources = [], {}

    m15 = {}
    for pair in C.PAIRS:
        try:
            m15[pair], sources[pair] = D.fetch_live_m15(pair)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{pair}: {exc}")
    missing = [p for p in C.PAIRS if p not in m15]
    # Spec v3: 28 feeds (22 tradeable + 6 strength-only). Abort if a DXY leg is down, more than 3 G10
    # feeds are down, or more than 8 feeds in total; otherwise the strength matrix uses what is available.
    if any(p in missing for p in C.DXY_WEIGHTS) or sum(p in C.G10_KEYS for p in missing) > 3 or len(missing) > 8:
        log.error("too many feeds down: %s", missing)
        _write(C.PATHS.status, {"last_scan": now.isoformat(), "ok": False, "errors": errors, "sources": sources})
        return 1

    dxy_src = "synthetic"
    try:
        dxy_h1, dxy_src = D.fetch_dxy_h1(m15)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"DXY: {exc}")
        dxy_h1 = D.resample(D.synthetic_dxy(m15), "1h")
    ctx = MarketContext.from_m15(m15, dxy_h1)
    news = D.fetch_calendar()
    validation = load_validation()
    status_map = combo_status(validation)
    ledger = P.load_ledger()
    P.update(ledger, m15)                                     # advance existing trades first

    known_ids = {s["id"] for s in ledger["signals"]}
    candidates, blocked, scanned = [], [], []
    for pair in m15:
        meta = C.PAIRS[pair]
        if not (meta.g10 or meta.strategies):       # strength-matrix input only: no chart, no strategies
            continue
        feats = build_features(pair, ctx)
        export_candles(pair, feats)
        export_candles(pair, ctx.features(pair, "H1"), suffix="_H1")
        for strat in C.PAIRS[pair].strategies:
            combo = status_map.get(f"{pair}:{strat}")
            state = combo["status"] if combo else "UNVALIDATED"
            if strat in C.POOLED_QUARANTINE:        # spec v3: disproven by the pooled test, never publish
                state = "QUARANTINED"
            override = C.MANUAL_OVERRIDES.get(f"{pair}:{strat}")
            if override and state != "ACTIVE" and combo:
                state = "OVERRIDE"
            scanned.append({"pair": pair, "strategy": strat, "status": state})
            if state not in ("ACTIVE", "OVERRIDE"):
                continue
            setups = generate_setups(pair, strat, feats, ctx, combo.get("live_params"),
                                     start_i=len(feats) - LOOKBACK_BARS,
                                     allow_tokyo=bool(combo.get("tokyo_enabled")))
            for s in setups:
                if s.id in known_ids:
                    continue
                if s.entry_type == "MARKET" and now - s.signal_time > MARKET_MAX_AGE:
                    continue
                if s.entry_type == "LIMIT" and now > s.fill_deadline:
                    continue
                if not news.get("ok"):
                    blocked.append({**s.to_json(), "blocked_by": "News feed unavailable (fail-closed)"})
                    continue
                ev = news_blocked(pair, s.signal_time, news["events"])
                if ev:
                    blocked.append({**s.to_json(), "blocked_by": f"{ev['currency']} {ev['title']} @ {ev['time']}"})
                    continue
                js = s.to_json()
                wr = combo["oos"].get("decided_win_rate") or combo["oos"]["win_rate"] or 0
                js["confidence"] = round(100 * wr, 1)
                js["timeframe"] = "H1" if strat in C.H1_STRATEGIES else "M15"
                js["validated_pf"] = combo["oos"]["profit_factor"]
                js["validated_trades"] = combo["oos"]["trades"]
                if state == "OVERRIDE":
                    js["override"] = True
                    js["override_note"] = override
                candidates.append(js)

    open_recs = [s for s in ledger["signals"] if s["status"] in P.OPEN]
    accepted = apply_portfolio_rules(candidates, open_recs)
    P.add_signals(ledger, accepted)
    P.update(ledger, m15)
    P.save_ledger(ledger)

    # ----------------------------------------------------------------- outputs
    open_now = [s for s in ledger["signals"] if s["status"] in P.OPEN]
    recent = sorted([s for s in ledger["signals"] if s["status"] not in P.OPEN],
                    key=lambda s: s.get("exit_time") or s["signal_time"], reverse=True)[:25]
    _write(C.PATHS.signals, {"generated_at": now.isoformat(), "mode": "live", "signals": open_now,
                             "recent": recent, "blocked": blocked[-20:], "scanned": scanned})

    sr = ctx.strength_rank.dropna()            # spec v2: rank-normalised 24h ROC matrix
    s_last = sr.iloc[-1]
    hist = sr.iloc[-48:]
    dxy_state = M.dxy_state(dxy_h1).iloc[-1]
    _write(C.PATHS.strength, {
        "generated_at": now.isoformat(), "mode": "live", "as_of": sr.index[-1].isoformat(), "method": "24h ROC, rank-normalised",
        "composite": {k: float(v) for k, v in ctx.strength.dropna().iloc[-1].items()},
        "scores": {k: float(v) for k, v in s_last.items()}, "ranks": M.strength_ranks(s_last),
        "history": {cur: [float(x) for x in hist[cur]] for cur in C.CURRENCIES},
        "dxy": {"bias": {1: "BULLISH", -1: "BEARISH", 0: "NEUTRAL"}[int(dxy_state["dxy_bias"])],
                "last": round(float(dxy_state["dxy_close"]), 3), "ema50": round(float(dxy_state["dxy_ema50"]), 3),
                "source": dxy_src},
    })
    upcoming = [e for e in news["events"] if pd.Timestamp(e["time"]) >= now - pd.Timedelta(minutes=C.NEWS_BLOCK_AFTER_MIN)]
    _write(C.PATHS.status, {
        "last_scan": now.isoformat(), "ok": True, "session": session_of(now), "sources": sources,
        "dxy_source": dxy_src, "errors": errors,
        "news": {"ok": news.get("ok"), "source": news.get("source"), "upcoming": upcoming[:12]},
        "validation_generated_at": validation.get("generated_at"),
        "active_combos": sum(1 for c in validation.get("combos", []) if c["status"] == "ACTIVE"),
        "override_combos": [{"combo": k, "note": v} for k, v in C.MANUAL_OVERRIDES.items()],
        "total_combos": sum(len(m.strategies) for m in C.PAIRS.values()),
    })
    log.info("scan done: %d new, %d open, %d blocked, errors=%d", len(accepted), len(open_now), len(blocked), len(errors))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
