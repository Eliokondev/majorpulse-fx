"""Explore on the first 24 months; the final 12 months are a sealed holdout.

Usage: python -m research.run_research /path/to/history_dir
"""
from __future__ import annotations

import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from engine import config as C
from engine.signal_engine import MarketContext, build_features
from engine.validator import simulate, trade_stats
from research.candidates import CANDIDATES, GRIDS

HIST = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/hist")
OUT = Path("/tmp/research")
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


def _job(args):
    cand, gi, pair = args
    p = GRIDS[cand][gi]
    setups = CANDIDATES[cand](pair, _FEATS[pair], _CTX, p)
    trades = simulate(setups, _CTX.m15[pair])
    return [dict(cand=cand, gi=gi, pair=pair, time=t["time"], r=t["r"], tier=t["tier"], status=t["status"]) for t in trades]


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    if not (OUT / "feats.pkl").exists():
        ctx = MarketContext.from_m15(_load())
        feats = {p: build_features(p, ctx) for p in C.PAIRS}
        pickle.dump(ctx, open(OUT / "ctx.pkl", "wb"))
        pickle.dump(feats, open(OUT / "feats.pkl", "wb"))
    jobs = [(c, gi, p) for c in GRIDS for gi in range(len(GRIDS[c])) for p in C.PAIRS]
    rows = []
    with ProcessPoolExecutor(initializer=_init) as ex:
        for res in ex.map(_job, jobs, chunksize=4):
            rows.extend(res)
    df = pd.DataFrame(rows)
    df.to_pickle(OUT / "trades.pkl")
    print("trades", len(df))
