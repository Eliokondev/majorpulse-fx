"""Research round 3: pooled validation exactly as fixed in research/PREREGISTRATION.md.

  python -m research.round3 --data DIR                  # development period only
  python -m research.round3 --data DIR --open-holdout   # holdout, once, dev-passing variants only

DIR holds <PAIR>_M15.csv.gz for all 28 pairs (history-long branch). The holdout is never read in
development mode: setups dated on/after HOLDOUT_START are dropped before they are simulated.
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
from engine.signal_engine import MarketContext, generate_setups, walk_trade  # noqa: E402
from engine.v3_strategies import V3, generate_v3  # noqa: E402
from engine.validator import monte_carlo, trade_stats  # noqa: E402

log = logging.getLogger("round3")
OUT = Path(__file__).resolve().parent / "results"
DEV_START = pd.Timestamp("2020-01-01", tz="UTC")
HOLDOUT_START = pd.Timestamp("2025-12-01", tz="UTC")
NEW_VARIANTS = list(V3)                                    # 9 pre-registered new variants
RETESTS = ["D", "S1_BREAKOUT", "S2_SWEEP"]                 # 3 existing ACTIVE modules
N_HYPOTHESES = len(NEW_VARIANTS) + len(RETESTS)            # 12
ALPHA = 0.05 / N_HYPOTHESES
D_LIVE_PARAMS = {"body": 0.6, "h4": False, "sl_atr": 0.5}  # EUR/JPY D's current production params

DEV_GATE = dict(min_trades=200, min_dwr=0.60, min_pf=1.35)
HOLDOUT_GATE = dict(min_trades=30, min_dwr=0.60, min_pf=1.35, max_mc_dd=8.5)

CTX: MarketContext | None = None


# --------------------------------------------------------------------------- data
def load_ctx(data_dir: Path) -> MarketContext:
    m15 = {}
    for key in C.PAIRS:
        df = pd.read_csv(data_dir / f"{key}_M15.csv.gz", index_col=0)
        df.index = pd.to_datetime(df.index, utc=True)
        m15[key] = df[["open", "high", "low", "close"]].astype(float).sort_index()
    return MarketContext.from_m15(m15)


# --------------------------------------------------------------------------- simulation
def _walk(setup, bars: pd.DataFrame) -> dict | None:
    window = bars.loc[setup.signal_time - pd.Timedelta(hours=1): setup.expiry + pd.Timedelta(hours=1)]
    res = walk_trade(setup, window)
    if res["status"] in ("CANCELLED", "PENDING", "ACTIVE") or res["r"] is None:
        return None
    return dict(pair=setup.pair, strategy=setup.strategy, time=setup.signal_time, exit_time=pd.Timestamp(res["exit_time"]),
                direction=setup.direction, r=res["r"], status=res["status"], rr=setup.rr,
                risk_pips=round(setup.risk / C.PAIRS[setup.pair].pip, 1))


def run_pair(args) -> list[dict]:
    pair, variants, mode = args
    ctx = CTX
    t0 = time.time()
    out = []
    for v in variants:
        if v in V3:
            setups = generate_v3(pair, v, ctx, start_i=0)
            bars, one_per_day = ctx.m15[pair], True
        elif v == "D":
            setups = generate_setups(pair, "D", ctx.features(pair, "M15"), ctx, D_LIVE_PARAMS, start_i=200)
            bars, one_per_day = ctx.m15[pair], False           # D's own rule: one per (day, session)
        else:                                                  # S1_BREAKOUT / S2_SWEEP: production walks H1
            setups = generate_setups(pair, v, ctx.features(pair, "H1"), ctx, None, start_i=0)
            bars, one_per_day = ctx.h1[pair], False
        if mode == "dev":
            setups = [s for s in setups if DEV_START <= s.signal_time < HOLDOUT_START]
        else:
            setups = [s for s in setups if s.signal_time >= HOLDOUT_START]
        setups.sort(key=lambda s: s.signal_time)
        busy_until, last_day = None, None
        for s in setups:
            if one_per_day and busy_until is not None and s.signal_time < busy_until:
                continue                                       # v3: one open position per pair
            if one_per_day and last_day == s.signal_time.normalize():
                continue
            t = _walk(s, bars)
            if t is None:
                continue
            out.append(t)
            busy_until, last_day = t["exit_time"], s.signal_time.normalize()
    if pair in C.TRADEABLE:
        ctx.__dict__.get("_feat_cache", {}).clear()
    log.info("%s done in %.0fs (%d trades)", pair, time.time() - t0, len(out))
    return out


# --------------------------------------------------------------------------- statistics
def bootstrap_p(df: pd.DataFrame, reps: int = 10_000, seed: int = 7) -> float:
    """One-sided p for H0: expectancy <= 0. Resamples whole UTC trading days (clusters)."""
    if len(df) < 2:
        return 1.0
    day = df["time"].dt.normalize()
    g = df.groupby(day)["r"].agg(["sum", "count"])
    sums, cnts = g["sum"].to_numpy(), g["count"].to_numpy()
    mean = sums.sum() / cnts.sum()
    rng = np.random.default_rng(seed)
    k = len(g)
    idx = rng.integers(0, k, size=(reps, k))
    boot = sums[idx].sum(axis=1) / cnts[idx].sum(axis=1)
    centred = boot - mean                                   # distribution under H0 (mean 0)
    return float((centred >= mean).mean())


def portfolio(df: pd.DataFrame) -> pd.DataFrame:
    """Live exposure rules: max 2 open trades per currency; correlated overlap sized 0.5R."""
    book, rows = [], []
    for t in df.sort_values("time").itertuples():
        book = [b for b in book if b.exit_time > t.time]
        meta = C.PAIRS[t.pair]
        exposure = max(sum(1 for b in book if cur in (C.PAIRS[b.pair].base, C.PAIRS[b.pair].quote))
                       for cur in (meta.base, meta.quote))
        if exposure >= C.MAX_SIGNALS_PER_CURRENCY:
            continue
        size = 1.0
        for grp in C.CORRELATION_GROUPS:
            if t.pair in grp and any(b.pair in grp and b.pair != t.pair for b in book):
                size = 0.5
        rows.append(dict(time=t.time, pair=t.pair, r=t.r, size=size))
        book.append(t)
    return pd.DataFrame(rows)


def mc_blocks(port: pd.DataFrame) -> list[dict]:
    if port.empty:
        return []
    out = []
    start = port["time"].min()
    while start <= port["time"].max():
        end = start + pd.DateOffset(months=12)
        blk = port[(port["time"] >= start) & (port["time"] < end)]
        if len(blk) >= 2:
            mc = monte_carlo((blk["r"] * blk["size"]).tolist())
            out.append(dict(start=start.date().isoformat(), trades=len(blk), dd_p95=mc["dd_p95"], dd_p50=mc["dd_p50"]))
        start = end
    return out


def summarise(df: pd.DataFrame) -> dict:
    st = trade_stats(df["r"].tolist(), df["status"].tolist()) if not df.empty else trade_stats([])
    return st


def evaluate(df: pd.DataFrame, mode: str) -> dict:
    st = summarise(df)
    p = bootstrap_p(df) if not df.empty else 1.0
    port = portfolio(df) if not df.empty else pd.DataFrame()
    blocks = mc_blocks(port)
    years = (df["time"].max() - df["time"].min()).days / 365.25 if len(df) > 1 else 0
    res = dict(stats=st, p_value=round(p, 5), alpha=round(ALPHA, 5), mc_blocks=blocks,
               portfolio=summarise(port.assign(status="")) if not port.empty else trade_stats([]),
               trades_per_day=round(len(df) / max(years * 260, 1), 2),
               by_pair={k: summarise(g) for k, g in df.groupby("pair")} if not df.empty else {},
               g10=summarise(df[df["pair"].isin(C.G10_KEYS)]) if not df.empty else trade_stats([]),
               crosses=summarise(df[~df["pair"].isin(C.G10_KEYS)]) if not df.empty else trade_stats([]),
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
    ap.add_argument("--variants", default=",".join(NEW_VARIANTS + RETESTS))
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    mode = "holdout" if a.open_holdout else "dev"
    variants = a.variants.split(",")
    lock = OUT / "HOLDOUT_OPENED.json"
    if mode == "holdout":
        if lock.exists():
            raise SystemExit(f"Holdout already opened ({lock}). It may be opened only once.")
        dev = json.loads((OUT / "dev_results.json").read_text())
        allowed = [v for v in variants if dev["variants"].get(v, {}).get("pass")]
        if not allowed:
            raise SystemExit("No variant passed development: the holdout stays sealed.")
        log.info("holdout variants (dev passers only): %s", allowed)
        variants = allowed
        lock.write_text(json.dumps(dict(opened_at=datetime.now(timezone.utc).isoformat(), variants=variants)))

    global CTX
    t0 = time.time()
    CTX = load_ctx(Path(a.data))
    log.info("context built in %.0fs", time.time() - t0)
    jobs = [(p, variants, mode) for p in C.TRADEABLE]
    if a.workers > 1:
        with Pool(a.workers) as pool:
            parts = pool.map(run_pair, jobs, chunksize=1)
    else:
        parts = [run_pair(j) for j in jobs]
    trades = pd.DataFrame([t for part in parts for t in part])
    trades.to_csv(OUT / f"{mode}_trades.csv.gz", index=False, compression="gzip")
    first = min(df.index[0] for df in CTX.m15.values())
    last = max(df.index[-1] for df in CTX.m15.values())
    result = dict(mode=mode, generated_at=datetime.now(timezone.utc).isoformat(),
                  data_range=[first.isoformat(), last.isoformat()],
                  period=[DEV_START.isoformat(), HOLDOUT_START.isoformat()] if mode == "dev"
                  else [HOLDOUT_START.isoformat(), last.isoformat()],
                  n_hypotheses=N_HYPOTHESES, alpha=ALPHA, variants={})
    for v in variants:
        df = trades[trades["strategy"] == v] if not trades.empty else trades
        result["variants"][v] = evaluate(df, mode)
        r = result["variants"][v]
        s = r["stats"]
        log.info("%-12s n=%5d rawWR=%s dWR=%s PF=%s E=%s p=%.4f %s", v, s["trades"], s["win_rate"],
                 s["decided_win_rate"], s["profit_factor"], s["expectancy_r"], r["p_value"],
                 "PASS" if r["pass"] else "fail")
    (OUT / f"{mode}_results.json").write_text(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
