"""Forensic walk-forward audit over the real DuckDB history.

    python -m backend.validation.run_audit

Steps: build engine frames and strands for all 25 instruments -> generate every family
trigger -> simulate each candidate at 1:1, 1:1.5 and 1:2 (plus 1, 2 and 4-bar delayed
entries) -> purged expanding walk-forward per tier: LightGBM fit, isotonic calibration and
a selection cut chosen on the purged calibration slice, then scored on the next test
window -> non-overlapping out-of-sample trades per (family, tier) -> statistics, gates and
status -> VALIDATION_REPORT.md, DuckDB audit tables, strategy_status.json and the final
per-tier models used live.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone

import numpy as np
import polars as pl

from backend.config import (
    DECISION_INTERVAL, GATES, INTERVAL_SECONDS, REPORT_PATH, ROUND_TRIP_COST, STORAGE_DIR,
    STRESS_COST_MULTIPLIER, TIERS, WALK_FORWARD, all_symbols, display_name,
)
from backend.data.store import MarketStore
from backend.engine.calibration import TierCalibrator, beta_posterior, reliability_curve
from backend.engine.engines import build_frames
from backend.engine.strands import add_strands
from backend.engine.strategies import FAMILIES, FAMILY_BY_CODE, generate_candidates, model_matrix
from backend.validation.backtester import EXPIRED, LOSS, WIN, non_overlapping, purged_walk_forward, simulate
from backend.validation.statistics import (
    block_bootstrap, brier, deflated_sharpe, half_life_minutes, summarize,
)

MODELS_DIR = STORAGE_DIR / "models"
STATUS_PATH = STORAGE_DIR / "strategy_status.json"
DELAYS = (0, 1, 2, 4)
BAR_MINUTES = INTERVAL_SECONDS[DECISION_INTERVAL] // 60


def tier_slug(name: str) -> str:
    return name.replace(":", "-").replace(".", "_")


def git_commit() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha[:10]
    try:
        return subprocess.check_output(["git", "rev-parse", "--short=10", "HEAD"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return "unknown"


# ------------------------------------------------------------------ candidates + simulation
def build_candidates(store: MarketStore, symbols: list[str] | None = None) -> tuple[dict[str, pl.DataFrame], pl.DataFrame]:
    frames = build_frames(store, symbols or all_symbols())
    frames = {s: add_strands(f) for s, f in frames.items()}
    parts = [generate_candidates(f) for f in frames.values() if f.height]
    parts = [p for p in parts if p.height]
    cands = pl.concat(parts, how="diagonal_relaxed").sort("symbol", "ts", "family") if parts else pl.DataFrame()
    return frames, cands


def simulate_tier(frames: dict[str, pl.DataFrame], cands: pl.DataFrame, reward: float,
                  max_hold: int = WALK_FORWARD.max_hold_bars) -> pl.DataFrame:
    out = []
    for sym, grp in cands.group_by("symbol", maintain_order=True):
        sym = sym[0] if isinstance(sym, tuple) else sym
        f = frames[sym]
        o, h, l, c = (f[x].to_numpy().astype(float) for x in ("open", "high", "low", "close"))
        close_ts = f["close_ts"].to_numpy()
        idx = grp["bar_idx"].to_numpy().astype(np.int64)
        d = grp["direction"].to_numpy().astype(float)
        sd = grp["stop_dist"].to_numpy().astype(float)
        cols = {}
        for k in DELAYS:
            r = simulate(o, h, l, c, idx, d, sd, reward, max_hold, delay=k)
            cols[f"gross_d{k}"] = r.gross_r
            cols[f"outcome_d{k}"] = r.outcome
            if k == 0:
                cols["entry"] = r.entry
                cols["exit_idx"] = r.exit_idx
                cols["exit_ts"] = np.where(r.exit_idx >= 0, close_ts[np.clip(r.exit_idx, 0, len(close_ts) - 1)], -1)
        out.append(grp.with_columns([pl.Series(k, v) for k, v in cols.items()]))
    sim = pl.concat(out, how="diagonal_relaxed")
    cost = sim["asset_class"].replace_strict(ROUND_TRIP_COST, return_dtype=pl.Float64)
    sim = sim.with_columns(cost.alias("cost_pct"))
    sim = sim.with_columns((pl.col("cost_pct") * pl.col("entry") / pl.col("stop_dist")).alias("cost_r"))
    sim = sim.with_columns(
        (pl.col("gross_d0") - pl.col("cost_r")).alias("net_r"),
        (pl.col("outcome_d0") == WIN).cast(pl.Int8).alias("win"),
    )
    return sim


# ------------------------------------------------------------------ walk-forward per tier
def walk_forward_tier(sim: pl.DataFrame, tier_name: str, log=print) -> tuple[pl.DataFrame, list[dict]]:
    data = sim.filter(pl.col("passes_contradiction") & pl.col("outcome_d0").is_in([WIN, LOSS, EXPIRED])).sort("close_ts")
    x = model_matrix(data).to_numpy()
    y = data["win"].to_numpy()
    r = data["net_r"].to_numpy()
    sig_ts = data["close_ts"].to_numpy()
    exit_ts = data["exit_ts"].to_numpy()
    embargo_ms = WALK_FORWARD.embargo_bars * INTERVAL_SECONDS[DECISION_INTERVAL] * 1000
    folds = purged_walk_forward(sig_ts, exit_ts, WALK_FORWARD.n_folds, WALK_FORWARD.min_train_fraction,
                                embargo_ms, WALK_FORWARD.calibration_fraction)
    p_oos = np.full(len(y), np.nan)
    sel_oos = np.zeros(len(y), dtype=bool)
    fold_id = np.full(len(y), -1, dtype=np.int16)
    fold_log = []
    for fd in folds:
        n_fit, n_cal, n_test = int(fd.fit_mask.sum()), int(fd.cal_mask.sum()), int(fd.test_mask.sum())
        entry = {"tier": tier_name, "fold": fd.k, "test_start": fd.test_start, "test_end": fd.test_end,
                 "n_fit": n_fit, "n_cal": n_cal, "n_test": n_test, "used": False}
        if n_fit < WALK_FORWARD.min_train_trades or n_cal < 50:
            fold_log.append(entry)
            continue
        cal = TierCalibrator(tier_name).fit(x[fd.fit_mask], y[fd.fit_mask], x[fd.cal_mask], y[fd.cal_mask], r[fd.cal_mask])
        p = cal.predict(x[fd.test_mask])
        p_oos[fd.test_mask] = p
        sel_oos[fd.test_mask] = cal.select(p)
        fold_id[fd.test_mask] = fd.k
        entry.update(used=True, threshold=cal.threshold, base_rate=cal.base_rate, cal_selected=cal.cal_selected,
                     cal_expectancy=cal.cal_expectancy, test_selected=int(cal.select(p).sum()))
        fold_log.append(entry)
        log(f"    {tier_name} fold {fd.k}: fit {n_fit} cal {n_cal} test {n_test} -> cut {cal.threshold:.3f}, "
            f"selected {entry['test_selected']}")
    oos = data.with_columns(pl.Series("p", p_oos), pl.Series("selected", sel_oos), pl.Series("fold", fold_id))
    return oos.filter(pl.col("fold") >= 0), fold_log


def fit_final_model(sim: pl.DataFrame, tier_name: str) -> TierCalibrator | None:
    data = sim.filter(pl.col("passes_contradiction") & pl.col("outcome_d0").is_in([WIN, LOSS, EXPIRED])).sort("close_ts")
    if data.height < WALK_FORWARD.min_train_trades + 50:
        return None
    x = model_matrix(data).to_numpy()
    y, r = data["win"].to_numpy(), data["net_r"].to_numpy()
    sig_ts, exit_ts = data["close_ts"].to_numpy(), data["exit_ts"].to_numpy()
    embargo_ms = WALK_FORWARD.embargo_bars * INTERVAL_SECONDS[DECISION_INTERVAL] * 1000
    cal_start = int(np.quantile(sig_ts, 1 - WALK_FORWARD.calibration_fraction))
    cal = sig_ts >= cal_start
    fit = exit_ts < cal_start - embargo_ms
    model = TierCalibrator(tier_name).fit(x[fit], y[fit], x[cal], y[cal], r[cal])
    model.save(MODELS_DIR / f"tier_{tier_slug(tier_name)}.json")
    return model


# ------------------------------------------------------------------ statistics per (family, tier)
def trade_stats(trades: pl.DataFrame, tier) -> dict:
    net = trades["net_r"].to_numpy()
    win = trades["win"].to_numpy()
    s = summarize(net, win)
    s["expired_share"] = float((trades["outcome_d0"] == EXPIRED).mean()) if trades.height else None
    s["posterior"] = beta_posterior(int(win.sum()), int(len(win)))
    exp_by_delay = {}
    for k in DELAYS:
        g = trades[f"gross_d{k}"].to_numpy()
        ok = ~np.isnan(g)
        exp_by_delay[k] = float((g[ok] - trades["cost_r"].to_numpy()[ok]).mean()) if ok.any() else None
    s["expectancy_by_delay"] = exp_by_delay
    g1 = trades["gross_d1"].to_numpy()
    ok = ~np.isnan(g1)
    s["delayed_expectancy_r"] = float((g1[ok] - STRESS_COST_MULTIPLIER * trades["cost_r"].to_numpy()[ok]).mean()) if ok.any() else None
    s["stressed_cost_expectancy_r"] = float((trades["gross_d0"] - STRESS_COST_MULTIPLIER * trades["cost_r"]).mean()) if trades.height else None
    s["half_life_minutes"] = half_life_minutes(exp_by_delay, BAR_MINUTES)
    if "p" in trades.columns and trades.height:
        p = trades["p"].to_numpy()
        s["brier"] = brier(p, win.astype(float))
        s["mean_p"] = float(p.mean())
    s["bootstrap"] = block_bootstrap(net, GATES.bootstrap_iterations)
    s["symbols"] = trades["symbol"].n_unique() if trades.height else 0
    return s


def classify(s: dict, tier, base_brier: float | None) -> tuple[str, list[str]]:
    n, e = s["n"], s["expectancy_r"]
    if n == 0 or e is None:
        return "EXPERIMENTAL", ["no out-of-sample trades"]
    if e <= 0:
        return "RETIRED", [f"net expectancy {e:+.3f}R <= 0"]
    failed = []
    if n < GATES.min_oos_trades:
        failed.append(f"only {n} OOS trades (< {GATES.min_oos_trades})")
    wr = s["posterior"]["mean"]
    if wr < tier.wr_low:
        failed.append(f"calibrated WR {wr:.1%} below {tier.wr_low:.0%}")
    elif wr > tier.wr_high:
        failed.append(f"calibrated WR {wr:.1%} above {tier.wr_high:.0%} (suspect overfit)")
    pf = s["profit_factor"]
    if pf is None or pf < GATES.min_profit_factor:
        failed.append(f"PF {pf if pf is None else round(pf, 2)} < {GATES.min_profit_factor}")
    if s.get("dsr") is None or s["dsr"] < GATES.min_dsr:
        failed.append(f"DSR {s.get('dsr') if s.get('dsr') is None else round(s['dsr'], 3)} < {GATES.min_dsr}")
    bp = s["bootstrap"]["p_expectancy_le_0"]
    if bp is None or bp >= GATES.max_bootstrap_p:
        failed.append(f"bootstrap P(E<=0) {bp if bp is None else round(bp, 3)} >= {GATES.max_bootstrap_p}")
    if s["delayed_expectancy_r"] is None or s["delayed_expectancy_r"] <= 0:
        failed.append("negative under 1-bar delay + 1.5x cost")
    if s["stressed_cost_expectancy_r"] is None or s["stressed_cost_expectancy_r"] <= 0:
        failed.append("negative at 1.5x cost")
    if s["half_life_minutes"] is None or s["half_life_minutes"] < GATES.min_half_life_minutes:
        failed.append("signal half-life < 15 min")
    if base_brier is not None and s.get("brier") is not None and s["brier"] > base_brier:
        failed.append("Brier worse than base rate")
    return ("PRODUCTION" if not failed else "EXPERIMENTAL"), failed


# ------------------------------------------------------------------ report
def _fmt(v, kind="f", nd=2):
    if v is None:
        return "—"
    if kind == "pct":
        return f"{v:.1%}"
    if kind == "r":
        return f"{v:+.3f}R"
    if isinstance(v, float) and v == float("inf"):
        return "∞"
    return f"{v:.{nd}f}" if isinstance(v, float) else str(v)


def write_report(result: dict) -> None:
    L = []
    L.append("# STRAND DESK AI — Validation Report\n")
    L.append(f"Generated {result['generated_at']} from commit `{result['commit']}` in {result['seconds']}s. "
             "Every number below comes from simulated trades on genuine stored market data, out of sample.\n")
    L.append("## Verdict\n")
    prod = [s for s in result["strategies"] if s["status"] == "PRODUCTION"]
    if prod:
        L.append(f"**{len(prod)} (family, tier) combination(s) passed every gate and are PRODUCTION:** "
                 + ", ".join(f"{s['family']} {s['tier']}" for s in prod) + ".\n")
    else:
        L.append(f"**No (family, tier) combination passed every gate.** Live output is `{result['no_trade_message']}` "
                 "until one does. EXPERIMENTAL combinations are paper-tracked as SHADOW signals only.\n")
    L.append("## Data\n")
    L.append(f"- Decision interval: {DECISION_INTERVAL}. Instruments with usable history: {result['data']['instruments']}.")
    L.append(f"- Window: {result['data']['first']} → {result['data']['last']} (crypto history is limited by Hyperliquid's 5000-candle window and grows run by run).")
    L.append(f"- Candidates generated: {result['data']['candidates']:,}; resolved and contradiction-filtered per tier: "
             + ", ".join(f"{t} {n:,}" for t, n in result['data']['resolved_by_tier'].items()) + ".")
    L.append("- Costs (round trip): crypto 0.06%, FX 0.02%, gold 0.03%, indices 0.03%. Stress: costs ×1.5 and a 1-bar entry delay.\n")
    L.append("## Method\n")
    L.append(f"- Purged expanding walk-forward: first {WALK_FORWARD.min_train_fraction:.0%} of the timeline train-only, then "
             f"{WALK_FORWARD.n_folds} test windows. Training rows must exit {WALK_FORWARD.embargo_bars} bars before a test window opens.")
    L.append(f"- Per tier: LightGBM fit → isotonic calibration and selection cut on the latest {WALK_FORWARD.calibration_fraction:.0%} of each training window (purged) → applied to the next test window.")
    L.append("- Intra-bar ambiguity (stop and target in one bar) = LOSS. Gaps through the stop exit at the open. Expiry after "
             f"{WALK_FORWARD.max_hold_bars} bars at the close.")
    L.append("- Win rate counts expired trades as non-wins. Calibrated WR is the Beta(1,1)-Binomial posterior mean over the OOS trades.")
    L.append(f"- PRODUCTION needs: ≥{GATES.min_oos_trades} OOS trades, calibrated WR inside the tier range, PF ≥ {GATES.min_profit_factor}, "
             f"DSR ≥ {GATES.min_dsr} (N = {result['n_trials']} trials), bootstrap P(E≤0) < {GATES.max_bootstrap_p}, positive after 1.5× cost "
             "and after a 1-bar delay, half-life ≥ 15 min, Brier no worse than the base rate. Negative expectancy = RETIRED.\n")
    L.append("## Level B — out-of-sample results by tier (model-selected, non-overlapping)\n")
    L.append("| Tier | Target WR | OOS trades | Observed WR | Calibrated WR (90% CI) | PF | Expectancy | Max DD | MC DD p95 | Brier | Base Brier |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for t in TIERS:
        s = result["tiers"][t.name]
        post = s["posterior"]
        L.append(f"| {t.name} | {t.wr_low:.0%}–{t.wr_high:.0%} | {s['n']} | {_fmt(s['win_rate'], 'pct')} | "
                 f"{_fmt(post['mean'], 'pct')} ({_fmt(post['ci_low'], 'pct')}–{_fmt(post['ci_high'], 'pct')}) | "
                 f"{_fmt(s['profit_factor'])} | {_fmt(s['expectancy_r'], 'r')} | {_fmt(s['max_drawdown_r'])}R | "
                 f"{_fmt(s['bootstrap']['max_dd_p95'])}R | {_fmt(s.get('brier'), nd=4)} | {_fmt(s.get('base_brier'), nd=4)} |")
    L.append("\nRule-only baseline (every contradiction-filtered trigger in the same test windows, no model, non-overlapping):\n")
    L.append("| Tier | Trades | WR | PF | Expectancy |")
    L.append("|---|---|---|---|---|")
    for t in TIERS:
        b = result["baseline"][t.name]
        L.append(f"| {t.name} | {b['n']} | {_fmt(b['win_rate'], 'pct')} | {_fmt(b['profit_factor'])} | {_fmt(b['expectancy_r'], 'r')} |")
    L.append("\n## Strategy status by (family, tier)\n")
    L.append("| Family | Tier | Status | OOS trades | WR | Calibrated WR | PF | Expectancy | 1-bar delay @1.5× cost | Half-life | DSR | Boot P(E≤0) | Why not PRODUCTION |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s in result["strategies"]:
        hl = s["half_life_minutes"]
        L.append(f"| {s['family']} {FAMILY_BY_CODE[s['family']].name} | {s['tier']} | **{s['status']}** | {s['n']} | "
                 f"{_fmt(s['win_rate'], 'pct')} | {_fmt(s['posterior']['mean'], 'pct')} | {_fmt(s['profit_factor'])} | "
                 f"{_fmt(s['expectancy_r'], 'r')} | {_fmt(s['delayed_expectancy_r'], 'r')} | "
                 f"{'—' if hl is None else f'{hl:.0f} min'} | {_fmt(s.get('dsr'), nd=3)} | "
                 f"{_fmt(s['bootstrap']['p_expectancy_le_0'], nd=3)} | {'; '.join(s['failed_gates']) or '—'} |")
    L.append("\n## Walk-forward folds\n")
    L.append("| Tier | Fold | Test window (UTC) | Fit | Cal | Test | Cut | Selected |")
    L.append("|---|---|---|---|---|---|---|---|")
    for f in result["folds"]:
        w = (f"{datetime.fromtimestamp(f['test_start'] / 1000, tz=timezone.utc):%Y-%m-%d} → "
             f"{datetime.fromtimestamp(f['test_end'] / 1000, tz=timezone.utc):%Y-%m-%d}")
        L.append(f"| {f['tier']} | {f['fold']} | {w} | {f['n_fit']} | {f['n_cal']} | {f['n_test']} | "
                 f"{_fmt(f.get('threshold'), nd=3) if f['used'] else 'skipped (too few training trades)'} | {f.get('test_selected', '—')} |")
    L.append("\n## Honest limits\n")
    L.append("- Order-book (E2 L2) and open-interest (E4) engines have no public history; they are live telemetry only and play no part in any decision.")
    L.append("- Yahoo 1h history covers the last 730 days; Hyperliquid serves the last 5000 candles per interval. Indices have no holiday calendar.")
    L.append("- These are backtests. Level C (the live SHA-256 ledger) is the only prospective evidence.")
    REPORT_PATH.write_text("\n".join(L) + "\n")


# ------------------------------------------------------------------ persistence
def persist(store: MarketStore, result: dict, trades_by_tier: dict[str, pl.DataFrame], reliability: dict) -> None:
    run_id = result["run_id"]
    store.execute("""CREATE TABLE IF NOT EXISTS audit_runs (run_id VARCHAR PRIMARY KEY, generated_at VARCHAR, commit VARCHAR, summary JSON)""")
    store.execute("""CREATE TABLE IF NOT EXISTS audit_strategy (run_id VARCHAR, family VARCHAR, tier VARCHAR, status VARCHAR,
        n INTEGER, win_rate DOUBLE, calibrated_wr DOUBLE, profit_factor DOUBLE, expectancy_r DOUBLE, max_drawdown_r DOUBLE,
        dsr DOUBLE, bootstrap_p DOUBLE, delayed_expectancy_r DOUBLE, half_life_minutes DOUBLE, detail JSON)""")
    store.execute("""CREATE TABLE IF NOT EXISTS audit_trades (run_id VARCHAR, tier VARCHAR, family VARCHAR, symbol VARCHAR,
        signal_ts BIGINT, exit_ts BIGINT, direction INTEGER, p DOUBLE, outcome INTEGER, win INTEGER, gross_r DOUBLE,
        cost_r DOUBLE, net_r DOUBLE, fold INTEGER)""")
    store.execute("""CREATE TABLE IF NOT EXISTS audit_reliability (run_id VARCHAR, tier VARCHAR, bin_low DOUBLE, bin_high DOUBLE,
        n INTEGER, mean_predicted DOUBLE, observed DOUBLE)""")
    store.execute("INSERT OR REPLACE INTO audit_runs VALUES (?,?,?,?)",
                  [run_id, result["generated_at"], result["commit"], json.dumps({k: v for k, v in result.items() if k != "strategies"}, default=str)])
    for s in result["strategies"]:
        store.execute("INSERT INTO audit_strategy VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            run_id, s["family"], s["tier"], s["status"], s["n"], s["win_rate"], s["posterior"]["mean"],
            None if s["profit_factor"] in (None, float("inf")) else s["profit_factor"], s["expectancy_r"],
            s["max_drawdown_r"], s.get("dsr"), s["bootstrap"]["p_expectancy_le_0"], s["delayed_expectancy_r"],
            s["half_life_minutes"], json.dumps(s, default=str)])
    for tier, t in trades_by_tier.items():
        if t.height == 0:
            continue
        frame = t.select(
            pl.lit(run_id).alias("run_id"), pl.lit(tier).alias("tier"), "family", "symbol",
            pl.col("close_ts").alias("signal_ts"), "exit_ts", pl.col("direction").cast(pl.Int32), "p",
            pl.col("outcome_d0").cast(pl.Int32).alias("outcome"), pl.col("win").cast(pl.Int32),
            pl.col("gross_d0").alias("gross_r"), "cost_r", "net_r", pl.col("fold").cast(pl.Int32))
        store.insert_frame("audit_trades", frame, "*")
    for tier, rows in reliability.items():
        for r in rows:
            store.execute("INSERT INTO audit_reliability VALUES (?,?,?,?,?,?,?)",
                          [run_id, tier, r["bin_low"], r["bin_high"], r["n"], r["mean_predicted"], r["observed"]])


def run(store: MarketStore | None = None, log=print) -> dict:
    t0 = time.time()
    own = store is None
    store = store or MarketStore()
    try:
        log("building engine frames and candidates ...")
        frames, cands = build_candidates(store)
        if cands.height == 0:
            raise RuntimeError("no candidates: is the store bootstrapped?")
        used = [s for s, f in frames.items() if f.height]
        first = min(int(f["ts"].min()) for f in frames.values() if f.height)
        last = max(int(f["close_ts"].max()) for f in frames.values() if f.height)
        log(f"  {cands.height:,} candidates across {len(used)} instruments")
        tier_results, baseline, folds_all, reliability, resolved, oos_by_tier = {}, {}, [], {}, {}, {}
        per_combo = []
        for tier in TIERS:
            log(f"  tier {tier.name}: simulating ...")
            sim = simulate_tier(frames, cands, tier.reward)
            resolved[tier.name] = int(sim.filter(pl.col("passes_contradiction") & pl.col("outcome_d0").is_in([WIN, LOSS, EXPIRED])).height)
            oos, flog = walk_forward_tier(sim, tier.name, log)
            folds_all.extend(flog)
            if oos.height:
                reliability[tier.name] = reliability_curve(oos["p"].to_numpy(), oos["win"].to_numpy().astype(float))
            base_oos = non_overlapping(oos, ["symbol", "family"])
            baseline[tier.name] = summarize(base_oos["net_r"].to_numpy(), base_oos["win"].to_numpy()) if base_oos.height else summarize(np.array([]), np.array([]))
            chosen = non_overlapping(oos.filter(pl.col("selected")), ["symbol", "family"]) if oos.height else oos
            oos_by_tier[tier.name] = chosen
            base_rate_brier = None
            if oos.height:
                # Brier of always predicting the walk-forward base rate, on the same selected trades
                fold_rates = {f["fold"]: f.get("base_rate") for f in flog if f["used"]}
                if chosen.height:
                    br = np.array([fold_rates[int(k)] for k in chosen["fold"].to_list()])
                    base_rate_brier = brier(br, chosen["win"].to_numpy().astype(float))
            ts_ = trade_stats(chosen, tier)
            ts_["base_brier"] = base_rate_brier
            tier_results[tier.name] = ts_
            for fam in FAMILIES:
                sub = chosen.filter(pl.col("family") == fam.code)
                s = trade_stats(sub, tier)
                s.update(family=fam.code, tier=tier.name, base_brier=base_rate_brier)
                per_combo.append(s)
            log(f"  tier {tier.name}: {ts_['n']} OOS trades, WR {_fmt(ts_['win_rate'], 'pct')}, E {_fmt(ts_['expectancy_r'], 'r')}")
            model = fit_final_model(sim, tier.name)
            log(f"  tier {tier.name}: final model {'saved' if model else 'not trained (too little data)'}"
                + (f", live cut {model.threshold:.3f}" if model else ""))
            for s in per_combo:
                if s["tier"] == tier.name:
                    s["live_threshold"] = model.threshold if model else None
                    s["live_model"] = model is not None
        # Deflated Sharpe across every (family, tier) that produced trades
        srs = [s["sharpe_per_trade"] for s in per_combo if s["sharpe_per_trade"] is not None and s["n"] >= 3]
        n_trials = max(len(srs), 1)
        sr_var = float(np.var(srs, ddof=1)) if len(srs) > 1 else 0.0
        for s in per_combo + list(tier_results.values()):
            s["dsr"] = deflated_sharpe(s["sharpe_per_trade"], s["n"], s["skew"], s["kurtosis"], n_trials, sr_var)
        tier_by = {t.name: t for t in TIERS}
        for s in per_combo:
            s["status"], s["failed_gates"] = classify(s, tier_by[s["tier"]], s.get("base_brier"))
            if not s.get("live_model") and s["status"] == "PRODUCTION":
                s["status"], s["failed_gates"] = "EXPERIMENTAL", ["no live model"]
        result = {
            "run_id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "commit": git_commit(), "seconds": round(time.time() - t0, 1),
            "no_trade_message": "NO QUALIFIED TRADE — MARKET CONDITIONS DO NOT SATISFY REQUIRED EDGE",
            "n_trials": n_trials,
            "data": {"instruments": len(used), "candidates": cands.height, "resolved_by_tier": resolved,
                     "first": datetime.fromtimestamp(first / 1000, tz=timezone.utc).strftime("%Y-%m-%d"),
                     "last": datetime.fromtimestamp(last / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")},
            "tiers": tier_results, "baseline": baseline, "folds": folds_all, "strategies": per_combo,
            "reliability": reliability,
        }
        result["seconds"] = round(time.time() - t0, 1)
        persist(store, result, oos_by_tier, reliability)
        STATUS_PATH.write_text(json.dumps(result, default=str, indent=1))
        write_report(result)
        log(f"report -> {REPORT_PATH}; status -> {STATUS_PATH}")
        return result
    finally:
        if own:
            store.close()


def main() -> int:
    res = run()
    counts = {}
    for s in res["strategies"]:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    print("status counts:", counts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
