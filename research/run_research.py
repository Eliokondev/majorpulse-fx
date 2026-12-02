"""Research runner. Explore on the first 24 months; the final 12 months are the holdout.

Each candidate setup is generated once at full structural runway, then re-targeted
for every tier cap in CAPS (the target only ever moves CLOSER than structure).
Usage: python -m research.run_research /path/to/history_dir
"""
from __future__ import annotations

import copy
import math
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from engine import config as C
from engine.signal_engine import MarketContext
from engine.validator import simulate
from research.candidates import CANDIDATES, CAPS, GRIDS

HIST = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/hist")
OUT = Path("/tmp/research2")
_CTX = _FEATS = None


def _load():
    m = {}
    for p in C.PAIRS:
        df = pd.read_csv(HIST / f"{p}_M15.csv.gz", index_col=0, parse_dates=True)
        df.index = pd.to_datetime(df.index, utc=True)
        m[p] = df
    return m


def _init():
    global _CTX, _FEATS
    _CTX = pickle.load(open(OUT / "ctx.pkl", "rb"))
    _FEATS = pickle.load(open(OUT / "feats.pkl", "rb"))


def retarget(s, cap):
    """Copy of setup `s` with the largest tier <= cap that still fits the runway."""
    tiers = [t for t in C.RR_TIERS[s.strategy] if cap is None or t <= cap + 1e-9]
    r_avail = s.context.get("r_avail")
    r_avail = math.inf if r_avail is None else r_avail
    fixed = "Mean-reversion" in s.barrier_label
    if fixed:
        rr = min(r_avail, max(tiers))
        tier = max(t for t in tiers if t <= rr + 1e-9)
    else:
        allowed = [t for t in tiers if t <= r_avail + 1e-9 and (t < 2.0 or s.context.get("trend_unlock"))]
        if not allowed:
            return None
        tier = rr = max(allowed)
    n = copy.copy(s)
    n.context = dict(s.context)
    n.rr, n.tier = rr, f"1:{tier:.1f}"
    n.tp = s.entry + s.direction * rr * s.risk
    n.breakeven_at_1r = tier >= 2.0
    return n


def _job(args):
    cand, gi, pair = args
    p = GRIDS[cand][gi]
    setups = CANDIDATES[cand](pair, _FEATS[(pair, p["tf"])], _CTX, p)
    rows = []
    for cap in CAPS:
        ss = [x for x in (retarget(s, cap) for s in setups) if x is not None]
        for t in simulate(ss, _CTX.m15[pair]):
            rows.append(dict(cand=cand, gi=gi, cap=cap if cap else 9.0, pair=pair, time=t["time"], r=t["r"],
                             tier=t["tier"], status=t["status"]))
    return rows


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if not (OUT / "feats.pkl").exists():
        ctx = MarketContext.from_m15(_load())
        feats = {(p, tf): ctx.features(p, tf) for p in C.PAIRS for tf in ("M15", "M30")}
        ctx.__dict__.pop("_feat_cache", None)
        pickle.dump(ctx, open(OUT / "ctx.pkl", "wb"))
        pickle.dump(feats, open(OUT / "feats.pkl", "wb"))
        print("features ready", flush=True)
    jobs = [(c, gi, p) for c in GRIDS for gi in range(len(GRIDS[c])) for p in C.PAIRS]
    rows, done = [], 0
    with ProcessPoolExecutor(initializer=_init) as ex:
        for res in ex.map(_job, jobs, chunksize=2):
            rows.extend(res)
            done += 1
            if done % 40 == 0:
                print(f"{done}/{len(jobs)}", flush=True)
    df = pd.DataFrame(rows)
    df.to_pickle(OUT / "trades.pkl")
    print("trades", len(df), flush=True)
