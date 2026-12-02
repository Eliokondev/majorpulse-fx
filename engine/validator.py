"""4-Gate Validation Protocol.

Gate 1  Rolling walk-forward (9m train / 3m out-of-sample, stepped 3m). Params are
        chosen on TRAIN only; only OOS trades are scored.
Gate 2  Monte Carlo: 1,000 shuffles of the OOS R-sequence at 1% risk; the 95th
        percentile max drawdown must stay <= 8%.
Gate 3  Auto-quarantine: OOS win rate < 60% or profit factor < 1.45 -> QUARANTINED.
Gate 4  Live paper ledger: once a combo has >= 20 closed paper trades, the same
        60% / 1.45 thresholds apply to live results too.

A combo with too few OOS trades is QUARANTINED as statistically unproven —
the engine never publishes a strategy it cannot measure.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import config as C
from .signal_engine import MarketContext, build_features, generate_setups, walk_trade

log = logging.getLogger("majorpulse.validator")
V = C.VALIDATION
LIVE_MIN_TRADES = 20


# --------------------------------------------------------------------------- metrics
def trade_stats(rs: list[float], statuses: list[str] | None = None) -> dict:
    """win_rate counts every closed trade (net R > 0 = win). decided_win_rate (spec v2)
    excludes breakeven exits: WIN / (WIN + LOSS)."""
    pairs = [(r, (statuses[i] if statuses else None)) for i, r in enumerate(rs) if r is not None]
    n = len(pairs)
    if n == 0:
        return dict(trades=0, win_rate=None, decided_win_rate=None, breakevens=0, profit_factor=None,
                    expectancy_r=None, total_r=0.0)
    arr = np.asarray([r for r, _ in pairs], dtype=float)
    decided = np.asarray([r for r, st in pairs if st != "BE_HIT"], dtype=float)
    gains, losses = arr[arr > 0].sum(), -arr[arr <= 0].sum()
    pf = float(gains / losses) if losses > 0 else (float("inf") if gains > 0 else 0.0)
    return dict(trades=n, win_rate=round(float((arr > 0).mean()), 4),
                decided_win_rate=round(float((decided > 0).mean()), 4) if len(decided) else None,
                breakevens=int(sum(1 for _, st in pairs if st == "BE_HIT")),
                profit_factor=round(pf, 3) if np.isfinite(pf) else 99.0,
                expectancy_r=round(float(arr.mean()), 4), total_r=round(float(arr.sum()), 3))


def max_drawdown_pct(rs: np.ndarray, risk_pct: float) -> float:
    eq = np.cumprod(1 + rs * risk_pct / 100.0)
    peak = np.maximum.accumulate(np.concatenate([[1.0], eq]))[1:]
    return float(((peak - eq) / peak).max() * 100) if len(eq) else 0.0


def monte_carlo(rs: list[float], runs: int = V.mc_runs, risk_pct: float = V.risk_per_trade_pct,
                seed: int = 7) -> dict:
    if len(rs) < 2:
        return dict(dd_p50=None, dd_p95=None, runs=0)
    rng = np.random.default_rng(seed)
    arr = np.asarray(rs, dtype=float)
    dds = np.array([max_drawdown_pct(rng.permutation(arr), risk_pct) for _ in range(runs)])
    return dict(dd_p50=round(float(np.percentile(dds, 50)), 2),
                dd_p95=round(float(np.percentile(dds, 95)), 2), runs=runs)


def _tier_bucket(tier: str) -> str:
    try:
        rr = float(str(tier).split(":")[1])
    except (IndexError, ValueError):
        rr = 0.0
    return "1:1.5-2.0" if rr >= 1.5 - 1e-9 else "1:0.8-1.5"


# --------------------------------------------------------------------------- simulation
def simulate(setups, bars: pd.DataFrame) -> list[dict]:
    trades = []
    for s in setups:
        window = bars.loc[s.signal_time - pd.Timedelta(minutes=15): s.expiry + pd.Timedelta(minutes=15)]
        res = walk_trade(s, window)
        if res["status"] in ("CANCELLED", "PENDING") or res["r"] is None:
            continue
        trades.append(dict(time=s.signal_time, r=res["r"], status=res["status"], tier=s.tier,
                           session=s.session, direction=s.direction))
    return trades


def _month_add(ts: pd.Timestamp, months: int) -> pd.Timestamp:
    return ts + pd.DateOffset(months=months)


def walk_forward(pair: str, strategy: str, feats: pd.DataFrame, ctx: MarketContext) -> dict:
    grid = C.PARAM_GRID[strategy]
    bars = ctx.m15[pair]
    by_param = []
    for p in grid:
        setups = generate_setups(pair, strategy, feats, ctx, p, start_i=200, allow_tokyo=True)
        by_param.append((p, pd.DataFrame(simulate(setups, bars))))

    start = feats.index[0].normalize()
    end = feats.index[-1]
    folds, oos = [], []
    k = 0
    while True:
        tr0 = _month_add(start, k * V.step_months)
        tr1 = _month_add(tr0, V.train_months)
        te1 = _month_add(tr1, V.test_months)
        if tr1 >= end:
            break
        te1 = min(te1, end)
        best, best_key = None, None
        for p, df in by_param:
            tr = df[(df["time"] >= tr0) & (df["time"] < tr1)] if not df.empty else df
            st = trade_stats(tr["r"].tolist() if not tr.empty else [])
            if st["trades"] < V.min_train_trades:
                continue
            key = (min(st["profit_factor"], 10), st["expectancy_r"])
            if best_key is None or key > best_key:
                best, best_key = (p, df, st), key
        if best is None:  # nothing tradeable in train: fall back to spec defaults (first grid item)
            p, df = by_param[0]
            best = (p, df, trade_stats([]))
        p, df, tr_st = best
        te = df[(df["time"] >= tr1) & (df["time"] < te1)] if not df.empty else df
        te_st = trade_stats(te["r"].tolist() if not te.empty else [])
        folds.append(dict(train=[tr0.date().isoformat(), tr1.date().isoformat()],
                          test=[tr1.date().isoformat(), te1.date().isoformat()],
                          params=p, train_stats=tr_st, test_stats=te_st))
        if not te.empty:
            oos.append(te)
        if te1 >= end:
            break
        k += 1
    oos_df = pd.concat(oos) if oos else pd.DataFrame(columns=["time", "r", "status", "tier", "session"])
    return dict(folds=folds, oos=oos_df, live_params=folds[-1]["params"] if folds else grid[0])


# --------------------------------------------------------------------------- gates
def evaluate_combo(pair: str, strategy: str, wf: dict, live: dict | None) -> dict:
    oos = wf["oos"]
    rs = oos["r"].tolist() if not oos.empty else []
    st = trade_stats(rs)
    mc = monte_carlo(rs)
    tiers = {b: trade_stats(oos[oos["tier"].map(_tier_bucket) == b]["r"].tolist()) if not oos.empty
             else trade_stats([]) for b in ("1:0.8-1.5", "1:1.5-2.0")}
    tokyo = trade_stats(oos[oos["session"] == "TOKYO"]["r"].tolist()) if not oos.empty else trade_stats([])
    reasons = []
    g1 = st["trades"] >= V.min_oos_trades
    if not g1:
        reasons.append(f"Only {st['trades']} OOS trades (< {V.min_oos_trades})")
    g2 = mc["dd_p95"] is not None and mc["dd_p95"] <= V.mc_dd_limit_pct
    if mc["dd_p95"] is not None and not g2:
        reasons.append(f"MC p95 drawdown {mc['dd_p95']}% > {V.mc_dd_limit_pct}%")
    g3 = st["trades"] > 0 and st["win_rate"] >= V.min_win_rate and st["profit_factor"] >= V.min_profit_factor
    if st["trades"] > 0 and not g3:
        reasons.append(f"OOS WR {st['win_rate']:.1%} / PF {st['profit_factor']} below 60% / 1.45")
    g4 = True
    if live and live.get("trades", 0) >= LIVE_MIN_TRADES:
        g4 = live["win_rate"] >= V.min_win_rate and live["profit_factor"] >= V.min_profit_factor
        if not g4:
            reasons.append(f"Live paper WR {live['win_rate']:.1%} / PF {live['profit_factor']} below gate")
    status = "ACTIVE" if (g1 and g2 and g3 and g4) else "QUARANTINED"
    return dict(pair=pair, symbol=C.PAIRS[pair].symbol, strategy=strategy,
                strategy_name=C.STRATEGY_NAMES[strategy], status=status, reasons=reasons,
                gates=dict(walk_forward=g1, monte_carlo=g2, win_rate_pf=g3, live_paper=g4),
                oos=st, monte_carlo=mc, by_tier=tiers, tokyo=tokyo,
                tokyo_enabled=bool(status == "ACTIVE" and tokyo["trades"] >= V.tokyo_min_trades
                                   and (tokyo["win_rate"] or 0) >= V.min_win_rate),
                live_params=wf["live_params"], folds=wf["folds"], live_paper=live)


# --------------------------------------------------------------------------- spec v2 (H1)
H1V = C.H1_VALIDATION


def validate_h1(pair: str, strategy: str, ctx: MarketContext, live: dict | None) -> dict:
    """730 days of H1: first 70% in-sample, last 30% out-of-sample (fixed spec parameters,
    so IS is reported for reference and the gates are applied to OOS only)."""
    f = ctx.features(pair, "H1")
    end = f.index[-1]
    start = end - pd.Timedelta(days=H1V.days)
    split = start + (end - start) * H1V.is_fraction
    setups = [s for s in generate_setups(pair, strategy, f, ctx, None, start_i=0) if s.signal_time >= start]
    trades = pd.DataFrame(simulate(setups, ctx.h1[pair]))
    if trades.empty:
        trades = pd.DataFrame(columns=["time", "r", "status", "tier", "session", "direction"])
    is_t, oos = trades[trades["time"] < split], trades[trades["time"] >= split]
    st_is = trade_stats(is_t["r"].tolist(), is_t["status"].tolist())
    st = trade_stats(oos["r"].tolist(), oos["status"].tolist())
    mc = monte_carlo(oos["r"].tolist())
    reasons = []
    g1 = st["trades"] >= H1V.min_oos_trades
    if not g1:
        reasons.append(f"Only {st['trades']} OOS trades (< {H1V.min_oos_trades})")
    g2 = mc["dd_p95"] is not None and mc["dd_p95"] <= H1V.mc_dd_limit_pct
    if mc["dd_p95"] is not None and not g2:
        reasons.append(f"MC p95 drawdown {mc['dd_p95']}% > {H1V.mc_dd_limit_pct}%")
    g3 = st["trades"] > 0 and (st["decided_win_rate"] or 0) >= H1V.min_decided_win_rate \
        and st["profit_factor"] >= H1V.min_profit_factor
    if st["trades"] > 0 and not g3:
        reasons.append(f"OOS decided WR {(st['decided_win_rate'] or 0):.1%} / PF {st['profit_factor']} "
                       f"below {H1V.min_decided_win_rate:.0%} / {H1V.min_profit_factor}")
    g4 = True
    if live and live.get("trades", 0) >= LIVE_MIN_TRADES:
        g4 = (live.get("decided_win_rate") or live["win_rate"]) >= H1V.min_decided_win_rate \
            and live["profit_factor"] >= H1V.min_profit_factor
        if not g4:
            reasons.append("Live paper results below gate")
    status = "ACTIVE" if (g1 and g2 and g3 and g4) else "QUARANTINED"
    oos_df = oos.assign(time=pd.to_datetime(oos["time"], utc=True)) if not oos.empty else oos
    return dict(pair=pair, symbol=C.PAIRS[pair].symbol, strategy=strategy, strategy_name=C.STRATEGY_NAMES[strategy],
                timeframe="H1", protocol="spec-v2 730d H1, 70% IS / 30% OOS", status=status, reasons=reasons,
                gates=dict(walk_forward=g1, monte_carlo=g2, win_rate_pf=g3, live_paper=g4),
                is_stats=st_is, oos=st, monte_carlo=mc,
                by_tier={b: trade_stats(oos[oos["tier"].map(_tier_bucket) == b]["r"].tolist(),
                                        oos[oos["tier"].map(_tier_bucket) == b]["status"].tolist())
                         for b in ("1:0.8-1.5", "1:1.5-2.0")} if not oos.empty else {},
                tokyo={}, tokyo_enabled=False, live_params={}, folds=[
                    dict(train=[start.date().isoformat(), split.date().isoformat()],
                         test=[split.date().isoformat(), end.date().isoformat()], params={},
                         train_stats=st_is, test_stats=st)],
                live_paper=live, _oos=oos_df)


def apply_pooled_quarantine(res: dict) -> dict:
    """Spec v3: modules disproven by the pre-registered pooled 22-pair test stay quarantined."""
    reason = C.POOLED_QUARANTINE.get(res["strategy"])
    res["gates"]["pooled"] = reason is None
    if reason:
        res["status"] = "QUARANTINED"
        res["reasons"] = [f"Pooled evidence: {reason}", *res["reasons"]]
    return res


def pooled_research_summary() -> dict | None:
    """Compact copy of research round 3 (pooled, pre-registered) for the terminal."""
    try:
        r = json.loads(C.POOLED_RESEARCH_FILE.read_text())
    except (OSError, ValueError):
        return None
    keep = ("stats", "p_value", "alpha", "checks", "pass", "g10", "crosses", "trades_per_day")
    return dict(mode=r["mode"], period=r["period"], data_range=r["data_range"], n_hypotheses=r["n_hypotheses"],
                alpha=r["alpha"], variants={v: {k: x.get(k) for k in keep} | {
                    "name": C.STRATEGY_NAMES.get(v, v),
                    "mc_dd_p95_worst": max((b["dd_p95"] for b in x.get("mc_blocks", []) if b["dd_p95"] is not None),
                                           default=None)} for v, x in r["variants"].items()})


def run_validation(ctx: MarketContext, live_by_combo: dict | None = None) -> dict:
    live_by_combo = live_by_combo or {}
    combos, all_oos = [], []
    for pair, meta in C.PAIRS.items():
        if not meta.strategies:
            continue
        feats = build_features(pair, ctx)
        for strat in meta.strategies:
            if strat in C.H1_STRATEGIES:
                log.info("H1 validation %s %s", pair, strat)
                res = apply_pooled_quarantine(validate_h1(pair, strat, ctx, live_by_combo.get(f"{pair}:{strat}")))
                o = res.pop("_oos")
                combos.append(res)
                if not o.empty:
                    o = o.copy()
                    o["combo"] = f"{pair}:{strat}"
                    o["active"] = res["status"] == "ACTIVE"
                    all_oos.append(o)
                continue
            log.info("walk-forward %s %s", pair, strat)
            wf = walk_forward(pair, strat, feats, ctx)
            res = apply_pooled_quarantine(evaluate_combo(pair, strat, wf, live_by_combo.get(f"{pair}:{strat}")))
            combos.append(res)
            if not wf["oos"].empty:
                o = wf["oos"].copy()
                o["combo"] = f"{pair}:{strat}"
                o["active"] = res["status"] == "ACTIVE"
                all_oos.append(o)
    oos = pd.concat(all_oos).sort_values("time") if all_oos else pd.DataFrame(columns=["time", "r", "tier", "active"])

    def curve(df):
        if df.empty:
            return []
        eq = df["r"].cumsum()
        step = max(1, len(df) // 300)
        return [dict(t=t.isoformat(), r=round(float(v), 3)) for t, v in zip(df["time"].iloc[::step], eq.iloc[::step])]

    active = oos[oos["active"]] if not oos.empty else oos
    summary = dict(
        all_combos=trade_stats(oos["r"].tolist() if not oos.empty else []),
        active_combos=trade_stats(active["r"].tolist() if not active.empty else []),
        by_tier={b: trade_stats(oos[oos["tier"].map(_tier_bucket) == b]["r"].tolist()) if not oos.empty
                 else trade_stats([]) for b in ("1:0.8-1.5", "1:1.5-2.0")},
        n_active=sum(c["status"] == "ACTIVE" for c in combos),
        n_quarantined=sum(c["status"] != "ACTIVE" for c in combos),
    )
    first = min(df.index[0] for df in ctx.m15.values())
    last = max(df.index[-1] for df in ctx.m15.values())
    return dict(generated_at=datetime.now(timezone.utc).isoformat(), mode="live",
                data_range=[first.isoformat(), last.isoformat()],
                protocol=dict(train_months=V.train_months, test_months=V.test_months, step_months=V.step_months,
                              mc_runs=V.mc_runs, mc_dd_limit_pct=V.mc_dd_limit_pct,
                              min_win_rate=V.min_win_rate, min_profit_factor=V.min_profit_factor,
                              min_oos_trades=V.min_oos_trades,
                              notes=["Spread charged on every trade; SL assumed first when SL and TP share a candle.",
                                     "Historical news blackout is not simulated (no free historical calendar)."]),
                summary=summary, equity_curve_oos_all=curve(oos), equity_curve_oos_active=curve(active),
                combos=combos, pooled_research=pooled_research_summary())


def load_validation() -> dict:
    if C.PATHS.validation.exists():
        return json.loads(C.PATHS.validation.read_text())
    return {"combos": [], "mode": "none"}


def combo_status(validation: dict) -> dict[str, dict]:
    return {f"{c['pair']}:{c['strategy']}": c for c in validation.get("combos", [])}
