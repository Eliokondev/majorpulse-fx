"""Gate 2: no look-ahead, contradiction rejection, independent per-tier probabilities."""
from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from backend.config import DUCKDB_PATH, TIERS, RuntimeFlags
from backend.data.store import MarketStore
from backend.engine.calibration import TierCalibrator, beta_posterior
from backend.engine.decision import REJECTED, evaluate
from backend.engine.engines import compute_engines, reference_series
from backend.engine.strands import STRAND_COLS, add_strands, registry
from backend.engine.strategies import FAMILIES, generate_candidates, model_matrix, route
from backend.validation.backtester import EXPIRED, LOSS, WIN
from backend.validation.run_audit import build_candidates, simulate_tier

CUT = 400  # bars kept identical; everything after is mutated


@pytest.fixture(scope="module")
def store():
    assert DUCKDB_PATH.exists(), "Gate 1 must run first"
    s = MarketStore(read_only=True)
    yield s
    s.close()


def _inputs(store, sym, ref_sym):
    df1 = store.candles(sym, "1h").tail(1500)
    df4 = store.candles(sym, "4h")
    fund = store.funding(sym) if sym in ("BTC", "ETH", "SOL") else None
    ref = reference_series(store.candles(ref_sym, "1h"))
    return df1, df4, fund, ref


def _numeric_cols(df):
    return [c for c, t in df.schema.items() if t.is_numeric() or t == pl.Boolean or t == pl.Utf8]


@pytest.mark.parametrize("sym,ref_sym", [("BTC", "ETH"), ("SOL", "BTC"), ("EURUSD=X", "^GSPC"), ("^GDAXI", "^GSPC")])
def test_mutating_future_bars_leaves_past_bit_identical(store, sym, ref_sym):
    df1, df4, fund, ref = _inputs(store, sym, ref_sym)
    cutoff_ts = df1["ts"][CUT]
    base = add_strands(compute_engines(sym, df1, df4, fund, ref))
    mutated_1h = df1.with_columns(
        pl.when(pl.col("ts") >= cutoff_ts).then(pl.col(c) * 1.37).otherwise(pl.col(c)).alias(c)
        for c in ("open", "high", "low", "close")
    ).with_columns(pl.when(pl.col("ts") >= cutoff_ts).then(pl.col("volume") * 7 + 1).otherwise(pl.col("volume")).alias("volume"))
    mutated_4h = df4.with_columns(
        pl.when(pl.col("ts") >= cutoff_ts).then(pl.col(c) * 0.71).otherwise(pl.col(c)).alias(c)
        for c in ("open", "high", "low", "close"))
    mutated_fund = None if fund is None else fund.with_columns(
        pl.when(pl.col("ts") >= cutoff_ts).then(pl.col("rate") * -9).otherwise(pl.col("rate")).alias("rate"))
    mut = add_strands(compute_engines(sym, mutated_1h, mutated_4h, mutated_fund, ref))
    cols = _numeric_cols(base)
    past_base = base.filter(pl.col("ts") < cutoff_ts).select(cols)
    past_mut = mut.filter(pl.col("ts") < cutoff_ts).select(cols)
    assert past_base.height == CUT
    for c in cols:
        a, b = past_base[c], past_mut[c]
        assert a.equals(b, check_names=True, null_equal=True), f"{sym}: column {c} changed after mutating the future"
    # and the future really did change, so the test has teeth
    assert not base.filter(pl.col("ts") >= cutoff_ts)["close"].equals(mut.filter(pl.col("ts") >= cutoff_ts)["close"])


def test_truncated_history_matches_full_history(store):
    df1, df4, fund, ref = _inputs(store, "ETH", "BTC")
    full = add_strands(compute_engines("ETH", df1, df4, fund, ref))
    part = add_strands(compute_engines("ETH", df1.head(CUT), df4, fund, ref))
    cols = _numeric_cols(full)
    assert full.head(CUT).select(cols).equals(part.select(cols), null_equal=True)


@pytest.fixture(scope="module")
def candidates(store):
    frames, cands = build_candidates(store, ["BTC", "ETH", "SOL", "XRP", "EURUSD=X", "GBPUSD=X", "USDJPY=X", "^GSPC", "^NDX"])
    assert cands.height > 0
    return frames, cands


def test_strand_registry_and_routing():
    reg = registry()
    assert len([r for r in reg if r["validated"]]) >= 24
    assert len(FAMILIES) == 8
    assert route("DISORDERLY_SHOCK") == ["F7"]
    assert "F4" in route("RANGE_BOUND") and "F4" not in route("STRONG_TREND_BULL")


def test_contradiction_rejection(candidates):
    _, cands = candidates
    assert {"contradiction", "passes_contradiction"} <= set(cands.columns)
    contra = cands.filter(pl.col("contradiction") > 0.35)
    clean = cands.filter(pl.col("contradiction") <= 0.35)
    assert contra.height > 0 and clean.height > 0
    assert not contra["passes_contradiction"].any() and clean["passes_contradiction"].all()
    # recompute one ratio by hand from the strand votes
    row = contra.row(0, named=True)
    votes = np.array([row[c] for c in STRAND_COLS])
    agree, oppose = (votes == row["direction"]).sum(), (votes == -row["direction"]).sum()
    assert abs(oppose / (agree + oppose) - row["contradiction"]) < 1e-12
    dec = evaluate(row, "1:1", 0.99, 0.0, {"status": "PRODUCTION", "delayed_expectancy_r": 0.5, "half_life_minutes": 120},
                   {"status": "FRESH"}, RuntimeFlags(), {})
    assert dec.verdict == REJECTED
    assert dec.stages[0].stage == "contradiction" and not dec.stages[0].passed


def test_independent_tier_probabilities(candidates):
    frames, cands = candidates
    results = {}
    for tier in TIERS:
        sim = simulate_tier(frames, cands, tier.reward)
        data = sim.filter(pl.col("passes_contradiction") & pl.col("outcome_d0").is_in([WIN, LOSS, EXPIRED])).sort("close_ts")
        assert data.height > 300
        x = model_matrix(data).to_numpy()
        y = data["win"].to_numpy()
        r = data["net_r"].to_numpy()
        cut = int(data.height * 0.6)
        cal_end = int(data.height * 0.8)
        model = TierCalibrator(tier.name).fit(x[:cut], y[:cut], x[cut:cal_end], y[cut:cal_end], r[cut:cal_end])
        p = model.predict(x[cal_end:])
        assert np.all((p >= 0) & (p <= 1))
        assert np.all(np.diff(model.iso_y) >= -1e-12), "isotonic map must be non-decreasing"
        results[tier.name] = (float(y.mean()), model, x[cal_end:])
    # wider targets are hit less often, and each tier's model gives its own probabilities
    assert results["1:1"][0] > results["1:1.5"][0] > results["1:2"][0]
    common = results["1:1"][2]  # score every tier's model on the same candidate rows
    p11, p12 = results["1:1"][1].predict(common), results["1:2"][1].predict(common)
    assert not np.allclose(p11, p12)
    assert p11.mean() > p12.mean()


def test_beta_binomial_posterior():
    post = beta_posterior(70, 100)
    assert abs(post["mean"] - 71 / 102) < 1e-12
    assert post["ci_low"] < post["mean"] < post["ci_high"]


def test_live_candidate_generation_is_last_bar_only(candidates):
    frames, _ = candidates
    f = frames["BTC"]
    last = generate_candidates(f, only_last=True)
    if last.height:
        assert (last["ts"] == f["ts"][-1]).all()
