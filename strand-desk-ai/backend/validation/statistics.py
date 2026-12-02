"""Performance statistics: win rate, profit factor, expectancy, drawdown, Brier score,
Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014) and a circular block bootstrap."""
from __future__ import annotations

import math

import numpy as np
from scipy import stats

EULER_GAMMA = 0.5772156649015329


def max_drawdown(r: np.ndarray) -> float:
    if r.size == 0:
        return 0.0
    equity = np.concatenate([[0.0], np.cumsum(r)])
    peak = np.maximum.accumulate(equity)
    return float((peak - equity).max())


def profit_factor(r: np.ndarray) -> float | None:
    gains = r[r > 0].sum()
    losses = -r[r < 0].sum()
    if losses == 0:
        return None if gains == 0 else float("inf")
    return float(gains / losses)


def summarize(net_r: np.ndarray, wins: np.ndarray) -> dict:
    n = int(net_r.size)
    if n == 0:
        return {"n": 0, "wins": 0, "win_rate": None, "profit_factor": None, "expectancy_r": None,
                "total_r": 0.0, "max_drawdown_r": 0.0, "sharpe_per_trade": None, "skew": None, "kurtosis": None}
    sd = float(net_r.std(ddof=1)) if n > 1 else 0.0
    return {
        "n": n, "wins": int(wins.sum()), "win_rate": float(wins.mean()),
        "profit_factor": profit_factor(net_r), "expectancy_r": float(net_r.mean()),
        "total_r": float(net_r.sum()), "max_drawdown_r": max_drawdown(net_r),
        "sharpe_per_trade": float(net_r.mean() / sd) if sd > 0 else None,
        "skew": float(stats.skew(net_r)) if n > 2 else None,
        "kurtosis": float(stats.kurtosis(net_r, fisher=False)) if n > 3 else None,
    }


def brier(p: np.ndarray, y: np.ndarray) -> float | None:
    if p.size == 0:
        return None
    return float(np.mean((p - y) ** 2))


def expected_max_sharpe(n_trials: int, sr_variance: float) -> float:
    """Expected maximum Sharpe among N unskilled trials (the DSR benchmark SR0)."""
    if n_trials <= 1 or sr_variance <= 0:
        return 0.0
    z1 = stats.norm.ppf(1 - 1.0 / n_trials)
    z2 = stats.norm.ppf(1 - 1.0 / (n_trials * math.e))
    return math.sqrt(sr_variance) * ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)


def deflated_sharpe(sr: float | None, n_obs: int, skew: float | None, kurt: float | None,
                    n_trials: int, sr_variance: float) -> float | None:
    """Probability that the true Sharpe exceeds the best of `n_trials` unskilled strategies."""
    if sr is None or n_obs < 3:
        return None
    sr0 = expected_max_sharpe(n_trials, sr_variance)
    g3 = skew or 0.0
    g4 = kurt or 3.0
    denom = 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2
    if denom <= 0:
        return None
    return float(stats.norm.cdf((sr - sr0) * math.sqrt(n_obs - 1) / math.sqrt(denom)))


def block_bootstrap(net_r: np.ndarray, iterations: int = 500, block: int | None = None, seed: int = 11) -> dict:
    """Circular block bootstrap of the trade sequence (keeps short-range dependence)."""
    n = net_r.size
    if n < 5:
        return {"iterations": 0, "block": None, "p_expectancy_le_0": None, "expectancy_ci90": None,
                "max_dd_p50": None, "max_dd_p95": None, "terminal_r_p05": None, "cone": []}
    block = block or max(3, int(round(math.sqrt(n))))
    rng = np.random.default_rng(seed)
    n_blocks = math.ceil(n / block)
    means = np.empty(iterations)
    dds = np.empty(iterations)
    paths = np.empty((iterations, n))
    ext = np.concatenate([net_r, net_r[:block]])
    for it in range(iterations):
        starts = rng.integers(0, n, n_blocks)
        sample = np.concatenate([ext[s:s + block] for s in starts])[:n]
        means[it] = sample.mean()
        dds[it] = max_drawdown(sample)
        paths[it] = np.cumsum(sample)
    steps = np.unique(np.linspace(0, n - 1, min(n, 60)).astype(int))
    cone = [{"trade": int(s + 1), "p05": float(np.percentile(paths[:, s], 5)), "p50": float(np.percentile(paths[:, s], 50)),
             "p95": float(np.percentile(paths[:, s], 95))} for s in steps]
    return {
        "iterations": iterations, "block": block,
        "p_expectancy_le_0": float((means <= 0).mean()),
        "expectancy_ci90": [float(np.percentile(means, 5)), float(np.percentile(means, 95))],
        "max_dd_p50": float(np.percentile(dds, 50)), "max_dd_p95": float(np.percentile(dds, 95)),
        "terminal_r_p05": float(np.percentile(paths[:, -1], 5)), "cone": cone,
    }


def half_life_minutes(expectancy_by_delay: dict[int, float], bar_minutes: int) -> float | None:
    """Delay (minutes) at which edge falls to half its undelayed value, linearly interpolated.

    Returns 0 if there is no edge to begin with; returns the largest tested delay if the edge
    never halves within the tested range (a lower bound).
    """
    e0 = expectancy_by_delay.get(0)
    if e0 is None or e0 <= 0:
        return 0.0
    ks = sorted(expectancy_by_delay)
    prev_k, prev_e = 0, e0
    for k in ks[1:]:
        e = expectancy_by_delay[k]
        if e is None:
            return None
        if e < 0.5 * e0:
            frac = (prev_e - 0.5 * e0) / (prev_e - e) if prev_e != e else 0.0
            return float((prev_k + frac * (k - prev_k)) * bar_minutes)
        prev_k, prev_e = k, e
    return float(ks[-1] * bar_minutes)
