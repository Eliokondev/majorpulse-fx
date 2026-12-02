"""Round-7 SMC signal payloads (spec section 5) for the site and notification workers.

Nothing is published unless its exact research cell is listed in SMC_APPROVED_CELLS.
That list is empty: no round-7 cell has passed the gates (see research/results/round7/).
Each payload is checked against engine/schemas/smc_signal.schema.json.

Live use (once a cell is approved): run on every entry-TF candle close, after the newest
bar is final:
    payloads = scan_latest(sym, ltf_df, tf, m15_df, smt)
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.smc import models as M
from research.smc.sim import TP_MODES, targets

SCHEMA = Path(__file__).resolve().parent / "schemas" / "smc_signal.schema.json"

# (model, gen, tf, tp_mode, killzone, smt) cells cleared for publication. Empty on purpose.
SMC_APPROVED_CELLS: set[tuple] = set()

MODEL_NAMES = {"M1": "4H_FVG_{tf}M_CONFIRMATION", "M2": "BSE_LIQUIDITY_{tf}M",
               "M3": "15M_TREND_SWEEP_{tf}M_REFINE", "M4": "4H_TREND_OTE"}


def _r(x: float, sym: str) -> float:
    return round(float(x), 3 if sym.endswith("JPY") else 2 if sym in ("XAUUSD", "US500", "NAS100") else 5)


def build_payload(cx: M.SymbolCtx, s: M.Setup, tp_mode: str) -> dict:
    tp, _ = targets([s], tp_mode)
    risk = abs(s.entry - s.sl)
    trig_t = pd.Timestamp(int(cx.ltf.t[s.place - 1] + cx.tf * M.NS_MIN), tz="UTC").tz_convert("America/New_York")
    k = TP_MODES[tp_mode][0]
    rr = k if k is not None else abs(tp[0] - s.entry) / risk
    tags = []
    if s.model == "M1":
        tags += [f"4H_{'BULLISH' if s.dir == 1 else 'BEARISH'}_FVG_TAP", f"{cx.tf}M_DISPLACEMENT_FVG"]
    if s.model in ("M2", "M3"):
        tags += [f"{'SELL' if s.dir == 1 else 'BUY'}_SIDE_SWEEP", f"{cx.tf}M_POST_SWEEP_FVG"]
    if s.model == "M4":
        tags += ["4H_SWING_TREND", "OTE_0705", "MULTI_WEEK_LIQUIDITY_TARGET"]
    if "smt_tag" in s.meta:
        tags.append(s.meta["smt_tag"])
    if trig_t.dayofweek in (0, 4):
        tags.append("MON_FRI_RANGE_WARNING")
    ann = {}
    if "htf_zone" in s.meta:
        z = s.meta["htf_zone"]
        ann["htf_zone"] = {"type": z[0], "top": _r(z[1], s.sym), "bottom": _r(z[2], s.sym)}
    if "ltf_zone" in s.meta:
        z = s.meta["ltf_zone"]
        ann["ltf_entry_zone"] = {"type": z[0], "top": _r(z[1], s.sym), "bottom": _r(z[2], s.sym)}
    if "sweep_extreme" in s.meta:
        ann["sweep_level"] = _r(s.meta["sweep_extreme"], s.sym)
    side = "above" if s.dir == -1 else "below"
    tf_label = "4H" if s.model == "M4" else f"{cx.tf}M"
    payload = {
        "signal_id": f"sig_{trig_t:%Y%m%d_%H%M}_{s.sym.lower()}_{s.model.lower()}",
        "timestamp_est": trig_t.isoformat(),
        "symbol": s.sym,
        "model": MODEL_NAMES[s.model].format(tf=cx.tf),
        "session": s.session,
        "direction": "LONG" if s.dir == 1 else "SHORT",
        "order_type": "LIMIT",
        "entry_price": _r(s.entry, s.sym),
        "stop_loss": _r(s.sl, s.sym),
        "take_profit_1": _r(s.entry + s.dir * min(rr, 2.0) * risk, s.sym),
        "take_profit_primary": _r(tp[0], s.sym),
        "risk_reward_ratio": round(float(rr), 2),
        "status": "PENDING_LIMIT",
        "invalidation_rule": (f"Cancel pending limit if a {tf_label} candle closes {side} {_r(s.sl, s.sym)}, "
                              f"if the primary TP is reached before the fill, or at "
                              f"{trig_t + pd.Timedelta(hours=120 if s.model == 'M4' else 8):%Y-%m-%d %H:%M} NY."),
        "confluence_tags": tags,
        "chart_annotations": ann,
    }
    validate(payload)
    return payload


def validate(payload: dict) -> None:
    schema = json.loads(SCHEMA.read_text())
    for key in schema["required"]:
        if key not in payload:
            raise ValueError(f"signal missing {key}")
    if payload["direction"] == "SHORT" and not payload["stop_loss"] > payload["entry_price"] > payload["take_profit_primary"]:
        raise ValueError("short levels out of order")
    if payload["direction"] == "LONG" and not payload["stop_loss"] < payload["entry_price"] < payload["take_profit_primary"]:
        raise ValueError("long levels out of order")


def scan_latest(sym: str, ltf_df: pd.DataFrame, tf: int, m15_df: pd.DataFrame, smt: M.SMT,
                approved: set[tuple] | None = None) -> list[dict]:
    """Payloads for setups whose order goes live on the next bar (trigger = newest closed bar)."""
    approved = SMC_APPROVED_CELLS if approved is None else approved
    if not approved:
        return []
    cx = M.SymbolCtx(sym, ltf_df, tf, m15_df)
    out = []
    gens = {"M1": lambda g: M.m1_setups(cx, g), "M2": lambda g: M.m2_setups(cx, g),
            "M3": lambda g: M.m3_setups(cx), "M4": lambda g: M.m4_setups(cx)}
    for model, gen, cell_tf, tp_mode, kz, smt_on in sorted(approved):
        if cell_tf != tf:
            continue
        for s in gens[model](gen):
            if s.place != cx.ltf.n:          # trigger bar must be the newest closed bar
                continue
            t = int(cx.ltf.t[-1] + tf * M.NS_MIN)
            s.smt, tag = smt.ok(sym, s.dir, t)
            if tag:
                s.meta["smt_tag"] = tag
            if (kz is True and not (s.kz and not s.news)) or (smt_on and not s.smt):
                continue
            out.append(build_payload(cx, s, tp_mode))
    return out
