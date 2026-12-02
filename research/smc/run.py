"""Round-7 exploratory matrix runner (development window only; the holdout stays sealed).

  python -m research.smc.run --m15 DIR [--smc DIR] [--tfs 15,5,1] [--symbols ...] [--out DIR]

--m15: folder with <SYM>_M15.csv.gz (history-long). --smc: folder with the history-smc
export (<SYM>_M5 / _M1 files, XAUUSD/US500/NAS100/DXY). Symbols without data are skipped
and listed in the summary.
"""
from __future__ import annotations

import argparse
import itertools
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import models as M
from .data import DEV_START, HOLDOUT_START, IS_END, TRADEABLE, load
from .sim import TP_MODES, run as simulate

OUT = Path(__file__).resolve().parents[1] / "results" / "round7"
GENS = {"M1": ["extreme", "closest"], "M2": ["FVG", "OB", "OTE"], "M3": [""], "M4": [""]}
GATE_A = dict(min_trades=200, min_exp=0.25, min_wr=0.38, min_pf=1.35, max_dd=8.0, min_retention=0.70)
GATE_B = dict(min_trades=200, min_wr=0.55, min_pf=1.35, tp_modes=("fixed1.5", "fixed2"))


def load_symbol(sym, tf, m15_dir, smc_dir):
    def find(t):
        for d in (smc_dir, m15_dir):
            if d and (Path(d) / f"{sym}_M{t}.csv.gz").exists():
                return load(sym, t, d)
        return None
    m15 = find(15)
    if m15 is None:                      # gold/indices: build 15M from 5M
        m5 = find(5)
        if m5 is None:
            return None, None
        m15 = m5.resample("15min", label="left", closed="left").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    ltf = m15 if tf == 15 else find(tf)
    return ltf, m15


def generate(cx, smt):
    out = {}
    for model, gens in GENS.items():
        if model == "M4" and cx.tf != 15:
            continue
        for g in gens:
            fn = {"M1": lambda: M.m1_setups(cx, g), "M2": lambda: M.m2_setups(cx, g),
                  "M3": lambda: M.m3_setups(cx), "M4": lambda: M.m4_setups(cx)}[model]
            setups = [s for s in fn() if cx.ltf.t[min(s.place, cx.ltf.n - 1)] >= DEV_START.value]
            for s in setups:
                t = int(cx.ltf.t[s.place - 1] + cx.tf * M.NS_MIN) if s.place > 0 else int(cx.ltf.t[0])
                s.smt, tag = smt.ok(cx.sym, s.dir, t)
                if tag:
                    s.meta["smt_tag"] = tag
            out[f"{model}|{g}" if g else model] = setups
    return out


def select(setups, res, kz: bool, smt: bool):
    """Filters, then one live order/position at a time per symbol (cell)."""
    idx = [n for n, s in enumerate(setups) if (not kz or (s.kz and not s.news)) and (not smt or s.smt)]
    idx.sort(key=lambda n: setups[n].place)
    taken, busy_until = [], -1
    for n in idx:
        if setups[n].place <= busy_until:
            continue
        busy_until = res["end"][n]
        if res["fill"][n] >= 0 and res["code"][n] != 5:
            taken.append(n)
    return taken


def metrics(tr: pd.DataFrame) -> dict:
    if tr.empty:
        return dict(n=0)
    R = tr["R"].to_numpy()
    tp, slc = (tr["code"] == 1).sum(), (tr["code"] == 2).sum()
    pos, neg = R[R > 0].sum(), -R[R < 0].sum()
    eq = np.cumprod(1 + 0.01 * tr.sort_values("exit_t")["R"].to_numpy())
    dd = (1 - eq / np.maximum.accumulate(np.r_[1.0, eq])[1:]).max() * 100
    return dict(n=len(R), dwr=tp / max(tp + slc, 1), pf=pos / neg if neg > 0 else np.inf, exp=R.mean(),
                be=int((tr["code"] == 3).sum()), time_exits=int((tr["code"] == 4).sum()), max_dd=dd,
                cost_r=tr["cost_r"].mean())


def boot_p(tr: pd.DataFrame, B: int = 2000, seed: int = 7) -> float:
    if len(tr) < 10:
        return np.nan
    day = tr.groupby(tr["fill_t"].dt.floor("D"))["R"].agg(["sum", "count"])
    s, c = day["sum"].to_numpy(), day["count"].to_numpy()
    rng = np.random.default_rng(seed)
    pick = rng.integers(0, len(s), size=(B, len(s)))
    means = s[pick].sum(1) / c[pick].sum(1)
    return float((means <= 0).mean())


def cell_row(key, tr):
    model, gen, tf, tp, kz, smt = key
    is_ = tr[tr["fill_t"] < IS_END]
    oos = tr[tr["fill_t"] >= IS_END]
    a, i, o = metrics(tr), metrics(is_), metrics(oos)
    row = dict(model=model, gen=gen, tf=tf, tp=tp, killzone=kz, smt=smt, **{f"all_{k}": v for k, v in a.items()},
               **{f"is_{k}": v for k, v in i.items()}, **{f"oos_{k}": v for k, v in o.items()})
    row["months"] = (tr["fill_t"].max() - tr["fill_t"].min()).days / 30.4 if len(tr) else 0
    row["trades_per_month"] = len(tr) / row["months"] if row["months"] else 0
    row["retention"] = (o.get("exp", np.nan) / i["exp"]) if i.get("n", 0) and i["exp"] > 0 else np.nan
    row["p_boot"] = boot_p(tr)
    g = GATE_A
    row["gate_a"] = bool(o.get("n", 0) >= g["min_trades"] and o["exp"] > g["min_exp"] and o["dwr"] >= g["min_wr"]
                         and o["pf"] >= g["min_pf"] and a["max_dd"] < g["max_dd"]
                         and row["retention"] == row["retention"] and row["retention"] >= g["min_retention"])
    g = GATE_B
    row["gate_b"] = bool(tp in g["tp_modes"] and o.get("n", 0) >= g["min_trades"] and o["dwr"] >= g["min_wr"]
                         and o["pf"] >= g["min_pf"])
    return row


def walk_forward(trades: pd.DataFrame, cells: list) -> list[dict]:
    """Rolling 24m selection / 6m test; best cell by train expectancy (>= 30 trades)."""
    folds = []
    starts = pd.date_range("2022-01-01", "2025-07-01", freq="6MS", tz="UTC")
    for model in sorted({c[0] for c in cells}):
        for tf in sorted({c[2] for c in cells if c[0] == model}):
            sel_tr, sel_te, picks = [], [], []
            for t0 in starts:
                t1 = min(t0 + pd.DateOffset(months=6), HOLDOUT_START)
                tr0 = t0 - pd.DateOffset(months=24)
                best, best_e = None, -np.inf
                for c in cells:
                    if c[0] != model or c[2] != tf:
                        continue
                    x = trades[c]
                    w = x[(x["fill_t"] >= tr0) & (x["fill_t"] < t0)]
                    if len(w) >= 30 and w["R"].mean() > best_e:
                        best, best_e = c, w["R"].mean()
                if best is None:
                    continue
                x = trades[best]
                te = x[(x["fill_t"] >= t0) & (x["fill_t"] < t1)]
                if len(te):
                    sel_tr.append(best_e)
                    sel_te.append(te["R"].mean())
                    picks.append("|".join(map(str, best)))
            if sel_tr:
                folds.append(dict(model=model, tf=tf, folds=len(sel_tr), is_exp=float(np.mean(sel_tr)),
                                  oos_exp=float(np.mean(sel_te)),
                                  wfe=float(np.mean(sel_te) / np.mean(sel_tr)) if np.mean(sel_tr) > 0 else None,
                                  picks=picks))
    return folds


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--m15", required=True)
    ap.add_argument("--smc", default=None)
    ap.add_argument("--tfs", default="15")
    ap.add_argument("--symbols", default=",".join(TRADEABLE))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--tp", default=",".join(TP_MODES), help="comma list of TP modes to run")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t_start = time.time()

    m15_all = {}
    for s in ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDJPY", "USDCAD", "USDCHF"]:
        _, m15_all[s] = load_symbol(s, 15, a.m15, a.smc)
    dxy = None
    if a.smc and (Path(a.smc) / "DXY_M5.csv.gz").exists():
        raw = pd.read_csv(Path(a.smc) / "DXY_M5.csv.gz", index_col=0)
        raw.index = pd.to_datetime(raw.index, utc=True)
        raw = raw[raw.index < HOLDOUT_START]
        dxy = raw.resample("15min").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    smt = M.SMT(m15_all, dxy)

    trades, skipped, setup_counts = {}, [], {}
    for tf in [int(x) for x in a.tfs.split(",")]:
        for sym in a.symbols.split(","):
            ltf, m15 = load_symbol(sym, tf, a.m15, a.smc)
            if ltf is None:
                skipped.append(f"{sym}@M{tf}")
                continue
            cx = M.SymbolCtx(sym, ltf, tf, m15)
            gens = generate(cx, smt)
            for gk, setups in gens.items():
                model, _, g = gk.partition("|")
                setup_counts[f"{gk}@M{tf}:{sym}"] = len(setups)
                for tp in a.tp.split(","):
                    res = simulate(cx, setups, tp)
                    for kz, sm in itertools.product([True, False], [True, False]):
                        if model == "M4" and not kz:
                            continue           # killzone filter does not apply to M4
                        sel = select(setups, res, kz, sm)
                        rows = [dict(sym=sym, dir=setups[n].dir,
                                     fill_t=cx.ltf.t[res["fill"][n]], exit_t=cx.ltf.t[res["end"][n]],
                                     R=res["R"][n], code=res["code"][n],
                                     cost_r=cx.inst.spread_px * cx.sess["spread_mult"][res["fill"][n]]
                                     / abs(setups[n].entry - setups[n].sl),
                                     risk_pips=abs(setups[n].entry - setups[n].sl) / cx.inst.pip) for n in sel]
                        key = (model, g or "-", tf, tp, kz if model != "M4" else "n/a", sm)
                        trades.setdefault(key, []).extend(rows)
            print(f"{sym} M{tf} done ({time.time() - t_start:.0f}s)", flush=True)

    frames = {}
    for k, rows in trades.items():
        df = pd.DataFrame(rows, columns=["sym", "dir", "fill_t", "exit_t", "R", "code", "cost_r", "risk_pips"])
        df["fill_t"] = pd.to_datetime(df["fill_t"], utc=True)
        df["exit_t"] = pd.to_datetime(df["exit_t"], utc=True)
        assert df.empty or df["fill_t"].max() < HOLDOUT_START
        frames[k] = df
    table = pd.DataFrame([cell_row(k, v) for k, v in frames.items()])
    n_cells = len(table)
    table["bonferroni_alpha"] = 0.05 / max(n_cells, 1)
    table = table.sort_values(["oos_exp"], ascending=False)
    table.to_csv(out / "matrix.csv", index=False)
    wf = walk_forward(frames, list(frames))
    allt = pd.concat([v.assign(cell="|".join(map(str, k))) for k, v in frames.items()])
    allt.to_csv(out / "trades.csv.gz", index=False, compression="gzip")
    per_sym = (allt.groupby(["cell", "sym"])["R"].agg(["count", "mean"]).reset_index())
    per_sym.to_csv(out / "per_symbol.csv", index=False)
    summary = dict(cells=n_cells, gate_a_pass=int(table["gate_a"].sum()), gate_b_pass=int(table["gate_b"].sum()),
                   skipped=skipped, tfs=a.tfs, symbols=a.symbols, walk_forward=wf, setups=setup_counts,
                   period=[DEV_START.isoformat(), HOLDOUT_START.isoformat()], holdout="sealed (not loaded)",
                   runtime_s=round(time.time() - t_start))
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k not in ("setups", "walk_forward")}, indent=1))


if __name__ == "__main__":
    main()
