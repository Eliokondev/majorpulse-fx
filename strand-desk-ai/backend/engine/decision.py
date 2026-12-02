"""Five-stage decision gate for live candidates.

1. Contradiction: share of validated strands voting against the trade <= 0.35.
2. Net expectancy: p*R - (1-p) - cost_R > 0 with the tier's calibrated probability p.
3. Counterfactual stress: still positive with costs x1.5, and the validated 1-bar-delayed
   entry expectancy for this (family, tier) is positive out of sample.
4. Survival: the validated signal half-life (delay at which edge halves) is >= 15 minutes.
5. Selective abstention: the (family, tier) is PRODUCTION, p clears the validated cut,
   the feed is fresh, no market-wide shock, no kill switch, the family is enabled, and the
   instrument's 48h correlation with every active signal is at most 0.75.

A candidate that passes 1-4 and every stage-5 check except PRODUCTION status, on a
(family, tier) that validation tagged EXPERIMENTAL, is logged as SHADOW for forward
testing and never shown as a qualified trade.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import polars as pl

from backend.config import GATES, ROUND_TRIP_COST, STRESS_COST_MULTIPLIER, TIERS, RuntimeFlags

QUALIFIED, SHADOW, REJECTED = "QUALIFIED", "SHADOW", "REJECTED"


@dataclass
class StageResult:
    stage: str
    passed: bool
    value: float | str | None
    limit: str
    detail: str = ""

    def as_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class Decision:
    symbol: str
    family: str
    tier: str
    direction: int
    verdict: str
    probability: float | None
    entry: float
    stop: float
    target: float
    reward: float
    cost_r: float
    expectancy_r: float | None
    stages: list[StageResult] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "stages"}
        d["stages"] = [s.as_dict() for s in self.stages]
        return d


def pair_correlation(a: pl.DataFrame, b: pl.DataFrame, hours: int = 48) -> float | None:
    if a.height == 0 or b.height == 0:
        return None
    j = a.select("hour_key", "ret").tail(hours * 3).join(b.select("hour_key", pl.col("ret").alias("ret_b")), on="hour_key")
    j = j.drop_nulls().tail(hours)
    if j.height < 24:
        return None
    x, y = j["ret"].to_numpy(), j["ret_b"].to_numpy()
    if x.std() == 0 or y.std() == 0:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def evaluate(candidate: dict, tier_name: str, probability: float | None, threshold: float,
             status: dict | None, feed: dict, flags: RuntimeFlags,
             active_correlations: dict[str, float | None]) -> Decision:
    tier = next(t for t in TIERS if t.name == tier_name)
    d = int(candidate["direction"])
    entry = float(candidate["close"])
    stop_dist = float(candidate["stop_dist"])
    stop = entry - d * stop_dist
    target = entry + d * tier.reward * stop_dist
    cost_r = ROUND_TRIP_COST[candidate["asset_class"]] * entry / stop_dist
    p = probability
    exp_r = None if p is None else p * tier.reward - (1 - p) - cost_r
    st = status or {}
    stages: list[StageResult] = []

    stages.append(StageResult("contradiction", candidate["contradiction"] <= GATES.contradiction_max,
                              round(float(candidate["contradiction"]), 3), f"<= {GATES.contradiction_max}"))
    stages.append(StageResult("net_expectancy", exp_r is not None and exp_r > 0,
                              None if exp_r is None else round(exp_r, 4), "> 0 R after costs",
                              f"p={p if p is None else round(p, 4)}, cost={cost_r:.3f}R"))
    stress_live = None if p is None else p * tier.reward - (1 - p) - STRESS_COST_MULTIPLIER * cost_r
    delayed = st.get("delayed_expectancy_r")
    stages.append(StageResult("counterfactual_stress",
                              stress_live is not None and stress_live > 0 and delayed is not None and delayed > 0,
                              None if stress_live is None else round(stress_live, 4), "> 0 R at 1.5x cost and 1-bar delay",
                              f"validated delayed-entry expectancy {delayed if delayed is None else round(delayed, 4)}R"))
    hl = st.get("half_life_minutes")
    stages.append(StageResult("signal_survival", hl is not None and hl >= GATES.min_half_life_minutes,
                              hl, f">= {GATES.min_half_life_minutes} min"))

    checks = {
        "status_production": st.get("status") == "PRODUCTION",
        "above_validated_cut": p is not None and p >= threshold,
        "feed_fresh": feed.get("status") == "FRESH",
        "no_market_shock": not bool(candidate.get("market_shock", False)),
        "kill_switch_off": not flags.kill_switch,
        "family_enabled": candidate["family"] not in flags.disabled_strategies,
    }
    worst_corr = max((abs(v) for v in active_correlations.values() if v is not None), default=0.0)
    checks["correlation_ok"] = worst_corr <= GATES.max_signal_correlation
    failed = [k for k, ok in checks.items() if not ok]
    stages.append(StageResult("selective_abstention", not failed, st.get("status", "UNVALIDATED"),
                              "PRODUCTION, fresh feed, no shock, kill switch off, corr <= 0.75",
                              "failed: " + ", ".join(failed) if failed else "all checks passed"))

    first_four = all(s.passed for s in stages[:4])
    if first_four and not failed:
        verdict = QUALIFIED
    elif first_four and failed == ["status_production"] and st.get("status") == "EXPERIMENTAL":
        verdict = SHADOW
    else:
        verdict = REJECTED
    return Decision(candidate["symbol"], candidate["family"], tier_name, d, verdict, p, entry, stop, target,
                    tier.reward, cost_r, exp_r, stages)
