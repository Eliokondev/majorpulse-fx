"""Research round 6: rule PDR1 (prior-day break and retest), pooled validation exactly as fixed in
research/PREREGISTRATION_R6.md. Statistics and trade walking are imported from round 3 unchanged.

  python -m research.round6 --data DIR                  # development period only
  python -m research.round6 --data DIR --open-holdout   # holdout, once, dev-passing variant only

DIR holds <PAIR>_M15.csv.gz for all 28 pairs (history-long branch). The holdout is never simulated
in development mode: setups dated on/after HOLDOUT_START are dropped before they are walked.
"""
from __future__ import annotations

import argparse
import json
import logging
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

log = logging.getLogger("round6")
OUT = Path(__file__).resolve().parent / "results"
DEV_START = pd.Timestamp("2020-01-01", tz="UTC")
HOLDOUT_START = pd.Timestamp("2025-12-01", tz="UTC")

VARIANT = "PDR1"
C.STRATEGY_NAMES.setdefault(VARIANT, "Prior-Day Break & Retest (R:R 1.3-2.0)")  # display label only
N_HYPOTHESES = 1
ALPHA = 0.05 / N_HYPOTHESES                  # 0.05
RETEST_WINDOW = 3                            # retest bar must be one of the next three H1 bars
MIN_STOP_PIPS = 15.0                         # this round's stop floor (replaces the base 6 pips)
STOP_ATR = 0.3
RR_LO, RR_HI = 1.3, 2.0
MAX_HOLD_HOURS = C.H1_MAX_HOLD_HOURS         # 72 h, as in earlier rounds

DEV_GATE = dict(min_trades=200, min_dwr=0.55, min_pf=1.35)        # owner target: 55 % decided WR
HOLDOUT_GATE = dict(min_trades=30, min_dwr=0.55, min_pf=1.35, max_mc_dd=8.5)

CTX: MarketContext | None = None


# --------------------------------------------------------------------------- PDR1 setups
def generate_pdr1(pair: str, ctx: MarketContext) -> list:
    """PDR1 setups for one pair (PREREGISTRATION_R6 §3). The level L is the PDH (long) or PDL (short)
    of the UTC day on which the break bar falls, and stays fixed for that break."""
    f = ctx.features(pair, "H1")
    o, h, l, c = (f[k].to_numpy() for k in ("open", "high", "low", "close"))
    pdh, pdl = f["pdh"].to_numpy(), f["pdl"].to_numpy()
    atr = f["atr"].to_numpy()
    hour_close = (f.index + pd.Timedelta(hours=1)).hour.to_numpy()
    active = (hour_close >= C.H1_ACTIVE_CLOSE_HOURS[0]) & (hour_close <= C.H1_ACTIVE_CLOSE_HOURS[1])
    n = len(f)
    out = []
    for j in range(1, n - 1):
        for d in (1, -1):
            L = pdh[j] if d > 0 else pdl[j]
            if not np.isfinite(L):
                continue
            # Break: bar j closes beyond L, and bar j-1 closed on the other side.
            brk = (c[j] > L and c[j - 1] <= L) if d > 0 else (c[j] < L and c[j - 1] >= L)
            if not brk:
                continue
            # Retest: the first bar k in the window that touches L and closes back beyond it.
            for k in range(j + 1, min(j + 1 + RETEST_WINDOW, n)):
                if d > 0:
                    if c[k - 1] <= L:                    # the break failed before k: no setup
                        break
                    touch = l[k] <= L and c[k] > L
                else:
                    if c[k - 1] >= L:
                        break
                    touch = h[k] >= L and c[k] < L
                if touch:
                    if active[k] and np.isfinite(atr[k]) and atr[k] > 0:
                        out.extend(_pdr1_setup(pair, ctx, f, k, d, float(L), float(atr[k])))
                    break
    return out


def _pdr1_setup(pair, ctx, f, k, d, L, a) -> list:
    meta = C.PAIRS[pair]
    row = f.iloc[k]
    close = float(f["close"].iloc[k])
    entry = close + d * 0.5 * meta.spread_pips * meta.pip        # adverse half-spread, as in §3
    if d > 0:
        sl = min(float(f["low"].iloc[k]), L) - STOP_ATR * a
    else:
        sl = max(float(f["high"].iloc[k]), L) + STOP_ATR * a
    if abs(entry - sl) / meta.pip < MIN_STOP_PIPS - 1e-9:        # this round's 15-pip floor
        return []
    barrier, lab = _nearest(collect_barriers(pair, ctx, f, k, d, close), close)
    s = make_setup(pair, VARIANT, d, row["t_close"], close, sl, barrier, lab, RR_LO, RR_HI,
                   row["t_close"] + pd.Timedelta(hours=MAX_HOLD_HOURS), a,
                   ["Prior-day " + ("high" if d > 0 else "low") + " break", "Retest held the level",
                    "Continuation entry"],
                   context={"level": round(L, 5)})
    return [s] if s else []


# --------------------------------------------------------------------------- simulation
def run_pair(args) -> list[dict]:
    pair, mode = args
    t0 = time.time()
    setups = generate_pdr1(pair, CTX)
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
    cost_r = (df["pair"].map(lambda q: C.PAIRS[q].spread_pips) / df["risk_pips"]).mean() if not df.empty else None
    res = dict(stats=st, p_value=round(p, 5), alpha=round(ALPHA, 5), mc_blocks=blocks,
               portfolio=summarise(port.assign(status="")) if not port.empty else summarise(pd.DataFrame(columns=["r", "status", "time"])),
               trades_per_day=round(len(df) / max(years * 260, 1), 2),
               avg_spread_cost_r=round(float(cost_r), 3) if cost_r is not None else None,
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
    lock = OUT / "R6_HOLDOUT_OPENED.json"
    if mode == "holdout":
        if lock.exists():
            raise SystemExit(f"Holdout already opened ({lock}). It may be opened only once.")
        dev = json.loads((OUT / "R6_dev_results.json").read_text())
        if not dev["variants"].get(VARIANT, {}).get("pass"):
            raise SystemExit("PDR1 did not pass development: the holdout stays sealed.")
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
    trades.to_csv(OUT / f"R6_{mode}_trades.csv.gz", index=False, compression="gzip")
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
    # Development writes R6_dev_results.json, which the holdout step reads to decide whether it may open.
    (OUT / f"R6_{mode}_results.json").write_text(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
