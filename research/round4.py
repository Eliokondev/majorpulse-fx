"""Research round 4: rule RN1 (round-number rejection), pooled validation exactly as fixed in
research/PREREGISTRATION_R4.md. Statistics and trade walking are imported from round 3 unchanged.

  python -m research.round4 --data DIR                  # development period only
  python -m research.round4 --data DIR --open-holdout   # holdout, once, dev-passing variant only

DIR holds <PAIR>_M15.csv.gz for all 28 pairs (history-long branch). The holdout is never simulated
in development mode: setups dated on/after HOLDOUT_START are dropped before they are walked.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
import time
from datetime import datetime, timezone
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import config as C  # noqa: E402
from engine.signal_engine import MarketContext, collect_barriers  # noqa: E402
from engine.v3_strategies import _nearest, make_setup  # noqa: E402
from research.round3 import _walk, bootstrap_p, load_ctx, mc_blocks, portfolio, summarise  # noqa: E402

log = logging.getLogger("round4")
OUT = Path(__file__).resolve().parent / "results"
DEV_START = pd.Timestamp("2020-01-01", tz="UTC")
HOLDOUT_START = pd.Timestamp("2025-12-01", tz="UTC")

VARIANT = "RN1"
C.STRATEGY_NAMES.setdefault(VARIANT, "Round-Number Rejection (R:R 1.0-1.2)")  # display label only
N_HYPOTHESES = 1
ALPHA = 0.05 / N_HYPOTHESES                  # 0.05
GRID_PIPS = 50.0                             # round levels every 50 pips (x.xx00 / x.xx50; JPY x.00 / x.50)
STOP_ATR = 0.3
RR_LO, RR_HI = 1.0, 1.2                      # structural R:R range (the target range in the brief)
MAX_HOLD_HOURS = C.H1_MAX_HOLD_HOURS         # 72 h, as in round 3

DEV_GATE = dict(min_trades=200, min_dwr=0.60, min_pf=1.35)
HOLDOUT_GATE = dict(min_trades=30, min_dwr=0.60, min_pf=1.35, max_mc_dd=8.5)

CTX: MarketContext | None = None


# --------------------------------------------------------------------------- RN1 setups
def generate_rn1(pair: str, ctx: MarketContext) -> list:
    """RN1 setups for one pair. Signal = closed H1 bar whose close time is 07:00–17:00 UTC."""
    meta = C.PAIRS[pair]
    pip = meta.pip
    f = ctx.features(pair, "H1")
    o, h, l, c = (f[k].to_numpy() for k in ("open", "high", "low", "close"))
    # Price on a pip grid, rounded to 1e-6 pip so float noise cannot move a level by one step.
    op, hp, lp, cp = (np.round(x / pip, 6) for x in (o, h, l, c))
    atr = f["atr"].to_numpy()
    hour_close = (f.index + pd.Timedelta(hours=1)).hour.to_numpy()
    active = (hour_close >= C.H1_ACTIVE_CLOSE_HOURS[0]) & (hour_close <= C.H1_ACTIVE_CLOSE_HOURS[1])
    out = []
    for i in np.flatnonzero(active):
        if not np.isfinite(atr[i]) or atr[i] <= 0:
            continue
        # Short: nearest level strictly above the open, touched by the high, bar closes below it.
        k_up = math.floor(op[i] / GRID_PIPS + 1e-9) + 1
        lv_up = k_up * GRID_PIPS
        if hp[i] >= lv_up and cp[i] < lv_up:
            out.extend(_rn1_setup(pair, ctx, f, i, -1, lv_up * pip, meta))
        # Long: nearest level strictly below the open, touched by the low, bar closes above it.
        k_dn = math.ceil(op[i] / GRID_PIPS - 1e-9) - 1
        lv_dn = k_dn * GRID_PIPS
        if lp[i] <= lv_dn and cp[i] > lv_dn:
            out.extend(_rn1_setup(pair, ctx, f, i, +1, lv_dn * pip, meta))
    return out


def _rn1_setup(pair, ctx, f, i, d, level, meta) -> list:
    row = f.iloc[i]
    atr_i = float(f["atr"].iloc[i])
    close = float(f["close"].iloc[i])
    if d < 0:
        sl = max(float(f["high"].iloc[i]), level) + STOP_ATR * atr_i
    else:
        sl = min(float(f["low"].iloc[i]), level) - STOP_ATR * atr_i
    barrier, lab = _nearest(collect_barriers(pair, ctx, f, i, d, close), close)
    s = make_setup(pair, VARIANT, d, row["t_close"], close, sl, barrier, lab, RR_LO, RR_HI,
                   row["t_close"] + pd.Timedelta(hours=MAX_HOLD_HOURS), atr_i,
                   ["Round level " + f"{level:.{3 if meta.pip == 0.01 else 5}f}",
                    "Rejection close back " + ("below" if d < 0 else "above") + " level"],
                   context={"level": round(level, 5)})
    return [s] if s else []


# --------------------------------------------------------------------------- simulation
def run_pair(args) -> list[dict]:
    pair, mode = args
    t0 = time.time()
    setups = generate_rn1(pair, CTX)
    if mode == "dev":
        setups = [s for s in setups if DEV_START <= s.signal_time < HOLDOUT_START]
    else:
        setups = [s for s in setups if s.signal_time >= HOLDOUT_START]
    setups.sort(key=lambda s: s.signal_time)
    bars = CTX.m15[pair]
    out, busy_until, last_day = [], None, None
    for s in setups:
        if busy_until is not None and s.signal_time < busy_until:
            continue                                   # one open position per pair
        if last_day == s.signal_time.normalize():
            continue                                   # at most one new setup per pair per UTC day
        t = _walk(s, bars)
        if t is None:
            continue
        out.append(t)
        busy_until, last_day = t["exit_time"], s.signal_time.normalize()
    log.info("%s done in %.0fs (%d trades)", pair, time.time() - t0, len(out))
    return out


# --------------------------------------------------------------------------- statistics
def evaluate(df: pd.DataFrame, mode: str) -> dict:
    st = summarise(df)
    p = bootstrap_p(df) if not df.empty else 1.0
    port = portfolio(df) if not df.empty else pd.DataFrame()
    blocks = mc_blocks(port)
    years = (df["time"].max() - df["time"].min()).days / 365.25 if len(df) > 1 else 0
    res = dict(stats=st, p_value=round(p, 5), alpha=round(ALPHA, 5), mc_blocks=blocks,
               portfolio=summarise(port.assign(status="")) if not port.empty else summarise(pd.DataFrame(columns=["r", "status", "time"])),
               trades_per_day=round(len(df) / max(years * 260, 1), 2),
               by_pair={k: summarise(g) for k, g in df.groupby("pair")} if not df.empty else {},
               g10=summarise(df[df["pair"].isin(C.G10_KEYS)]) if not df.empty else {},
               crosses=summarise(df[~df["pair"].isin(C.G10_KEYS)]) if not df.empty else {},
               by_year={str(y): summarise(g) for y, g in df.groupby(df["time"].dt.year)} if not df.empty else {})
    dwr, pf = st["decided_win_rate"] or 0, st["profit_factor"] or 0
    if mode == "dev":
        g = DEV_GATE
        checks = {"trades": st["trades"] >= g["min_trades"], "decided_wr": dwr >= g["min_dwr"],
                  "pf": pf >= g["min_pf"], "significance": p < ALPHA}
    else:
        g = HOLDOUT_GATE
        dd = blocks[0]["dd_p95"] if blocks else None
        checks = {"trades": st["trades"] >= g["min_trades"], "decided_wr": dwr >= g["min_dwr"],
                  "pf": pf >= g["min_pf"], "expectancy": (st["expectancy_r"] or 0) > 0,
                  "mc_dd": dd is not None and dd <= g["max_mc_dd"]}
    res["checks"], res["pass"] = checks, all(checks.values())
    return res


# --------------------------------------------------------------------------- main
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--open-holdout", action="store_true")
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    OUT.mkdir(exist_ok=True)
    mode = "holdout" if a.open_holdout else "dev"
    lock = OUT / "R4_HOLDOUT_OPENED.json"
    if mode == "holdout":
        if lock.exists():
            raise SystemExit(f"Holdout already opened ({lock}). It may be opened only once.")
        dev = json.loads((OUT / "R4_dev_results.json").read_text())
        if not dev["variants"].get(VARIANT, {}).get("pass"):
            raise SystemExit("RN1 did not pass development: the holdout stays sealed.")
        lock.write_text(json.dumps(dict(opened_at=datetime.now(timezone.utc).isoformat(), variants=[VARIANT])))

    global CTX
    t0 = time.time()
    CTX = load_ctx(Path(a.data))
    log.info("context built in %.0fs", time.time() - t0)
    jobs = [(p, mode) for p in C.TRADEABLE]
    if a.workers > 1:
        with Pool(a.workers) as pool:
            parts = pool.map(run_pair, jobs, chunksize=1)
    else:
        parts = [run_pair(j) for j in jobs]
    trades = pd.DataFrame([t for part in parts for t in part])
    trades.to_csv(OUT / f"R4_{mode}_trades.csv.gz", index=False, compression="gzip")
    first = min(df.index[0] for df in CTX.m15.values())
    last = max(df.index[-1] for df in CTX.m15.values())
    result = dict(variant=VARIANT, mode=mode, generated_at=datetime.now(timezone.utc).isoformat(),
                  data_range=[first.isoformat(), last.isoformat()],
                  period=[DEV_START.isoformat(), HOLDOUT_START.isoformat()] if mode == "dev"
                  else [HOLDOUT_START.isoformat(), last.isoformat()],
                  n_hypotheses=N_HYPOTHESES, alpha=ALPHA, variants={})
    r = evaluate(trades, mode)
    result["variants"][VARIANT] = r
    s = r["stats"]
    log.info("%-6s n=%5d rawWR=%s dWR=%s PF=%s E=%s p=%.5f %s", VARIANT, s["trades"], s["win_rate"],
             s["decided_win_rate"], s["profit_factor"], s["expectancy_r"], r["p_value"],
             "PASS" if r["pass"] else "fail")
    # Development writes R4_dev_results.json, which the holdout step reads to decide whether it may open.
    (OUT / f"R4_{mode}_results.json").write_text(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
