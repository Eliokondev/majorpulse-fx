"""SMC price-action primitives with explicit availability indices (zero look-ahead).

Conventions: index i refers to a bar; "available at k" means usable once bar k has CLOSED.
Arrays that look forward (mitigation index, first-cross index) are only compared against
the current bar, never read for their values ahead of time.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

try:
    from numba import njit
except ImportError:  # pragma: no cover - numba is optional (pure-python fallback)
    def njit(*a, **k):
        if a and callable(a[0]):
            return a[0]
        return lambda f: f

BIG = np.int64(2**62)


# ---------------------------------------------------------------- FVGs
def fvgs(h: np.ndarray, l: np.ndarray, max_fill: float = 0.75) -> dict[str, np.ndarray]:
    """All 3-candle FVGs. Returns arrays keyed by field, one row per FVG.

    bar: i (third candle). usable: i+1 (after the 75% immediate-fill check).
    dir: +1 bullish, -1 bearish. top/bottom: zone. valid: passes the 75% rule.
    """
    n = len(h)
    i = np.arange(2, n - 1)
    bull = h[i - 2] < l[i]
    bear = l[i - 2] > h[i]
    rows = []
    for d, m in ((1, bull), (-1, bear)):
        ii = i[m]
        if d == 1:
            top, bot = l[ii], h[ii - 2]
            fill = np.clip(top - l[ii + 1], 0, None)
        else:
            top, bot = l[ii - 2], h[ii]
            fill = np.clip(h[ii + 1] - bot, 0, None)
        size = top - bot
        rows.append(dict(bar=ii, usable=ii + 1, dir=np.full(len(ii), d), top=top, bottom=bot,
                         valid=fill <= max_fill * size))
    out = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
    order = np.argsort(out["bar"], kind="stable")
    return {k: v[order] for k, v in out.items()}


@njit(cache=True)
def _first_touch(h, l, start, level, direction, horizon):
    """First index >= start where the wick reaches `level` (direction +1: low <= level,
    -1: high >= level) within `horizon` bars; BIG if none."""
    n = len(h)
    out = np.full(len(start), BIG, dtype=np.int64)
    for k in range(len(start)):
        end = min(n, start[k] + horizon)
        for j in range(start[k], end):
            if direction[k] == 1:
                if l[j] <= level[k]:
                    out[k] = j
                    break
            else:
                if h[j] >= level[k]:
                    out[k] = j
                    break
    return out


def mitigation_index(h, l, f: dict, horizon: int) -> np.ndarray:
    """Index of the first wick entry into each FVG from bar i+2 on (freshness ends there)."""
    level = np.where(f["dir"] == 1, f["top"], f["bottom"])
    return _first_touch(h, l, (f["bar"] + 2).astype(np.int64), level.astype(np.float64),
                        f["dir"].astype(np.int64), horizon)


# ---------------------------------------------------------------- swings
def pivots(h: np.ndarray, l: np.ndarray, n: int) -> dict[str, np.ndarray]:
    """Fractal pivots, strict on both sides. confirm = bar + n (usable once it closes)."""
    N = len(h)
    hs = pd.Series(h)
    ls = pd.Series(l)
    left_h = hs.shift(1).rolling(n).max().to_numpy()
    right_h = hs[::-1].shift(1).rolling(n).max().to_numpy()[::-1]
    left_l = ls.shift(1).rolling(n).min().to_numpy()
    right_l = ls[::-1].shift(1).rolling(n).min().to_numpy()[::-1]
    ph = np.where((h > left_h) & (h > right_h))[0]
    pl = np.where((l < left_l) & (l < right_l))[0]
    ph = ph[ph + n < N]
    pl = pl[pl + n < N]
    return dict(ph=ph, ph_lvl=h[ph], ph_conf=ph + n, pl=pl, pl_lvl=l[pl], pl_conf=pl + n)


@njit(cache=True)
def _first_cross(h, l, start, level, side, horizon):
    """First index >= start with high > level (side +1, buy-side) or low < level (side -1)."""
    n = len(h)
    out = np.full(len(start), BIG, dtype=np.int64)
    for k in range(len(start)):
        end = min(n, start[k] + horizon)
        for j in range(start[k], end):
            if side[k] == 1:
                if h[j] > level[k]:
                    out[k] = j
                    break
            else:
                if l[j] < level[k]:
                    out[k] = j
                    break
    return out


def first_cross(h, l, start, level, side, horizon) -> np.ndarray:
    return _first_cross(h, l, np.asarray(start, np.int64), np.asarray(level, np.float64),
                        np.asarray(side, np.int64), int(horizon))


# ---------------------------------------------------------------- liquidity pools
def liquidity_pools(bars, sess: dict, pivot_n: int, life_bars: int) -> dict[str, np.ndarray]:
    """Buy-side (+1) and sell-side (-1) pools on one TF.

    Pivot pools: available from confirm+1, alive `life_bars` after the pivot bar.
    Asian range pools: high/low of the 20:00-00:00 NY session, available from the first
    bar at/after 00:00 NY, alive until 17:00 NY. Equal highs/lows are pivots inside
    0.1 ATR of each other; they are kept as separate pools and the sweep logic takes the
    highest/lowest level hit by a bar, so a run through a cluster counts once.
    """
    p = pivots(bars.h, bars.l, pivot_n)
    lv, side, avail, die = [], [], [], []
    lv += [p["ph_lvl"], p["pl_lvl"]]
    side += [np.ones(len(p["ph"])), -np.ones(len(p["pl"]))]
    avail += [p["ph_conf"] + 1, p["pl_conf"] + 1]
    die += [p["ph"] + life_bars, p["pl"] + life_bars]

    asian = sess["asian"]
    hm = sess["hm"]
    if asian.any():
        # Group consecutive Asian bars into blocks.
        start = np.where(asian & ~np.r_[False, asian[:-1]])[0]
        end = np.where(asian & ~np.r_[asian[1:], False])[0]
        for s, e in zip(start, end):
            a = e + 1
            if a >= bars.n:
                continue
            # alive until the first bar at/after 17:00 NY following the block (or 24h)
            stop = a
            lim = min(bars.n, a + (24 * 60) // max(bars.tf, 1))
            while stop < lim and not (12.0 <= hm[stop] < 20.0 and hm[stop] >= 17.0):
                stop += 1
            lv += [np.array([bars.h[s:e + 1].max()]), np.array([bars.l[s:e + 1].min()])]
            side += [np.array([1.0]), np.array([-1.0])]
            avail += [np.array([a]), np.array([a])]
            die += [np.array([stop]), np.array([stop])]
    out = dict(level=np.concatenate(lv), side=np.concatenate(side).astype(np.int64),
               avail=np.concatenate(avail).astype(np.int64), die=np.concatenate(die).astype(np.int64))
    out["cross"] = first_cross(bars.h, bars.l, out["avail"], out["level"], out["side"],
                               max(1, int((out["die"] - out["avail"]).max())))
    out["cross"] = np.where(out["cross"] < out["die"], out["cross"], BIG)
    return out


def displacement(o, c, h, l, atr_arr, body_atr: float = 0.7, body_frac: float = 0.6) -> np.ndarray:
    body = np.abs(c - o)
    rng = np.maximum(h - l, 1e-12)
    return np.sign(c - o) * ((body >= body_atr * atr_arr) & (body >= body_frac * rng))


def sweeps(bars, pools: dict) -> dict[str, np.ndarray]:
    """Liquidity sweeps. dir -1 = bearish sweep of buy-side (short setups), +1 = bullish.

    For each bar j that first-crosses one or more pools, take the most extreme pool hit.
    Bearish: close[j] < level (confirm = j) or bar j+1 is a bearish displacement closing
    below the level with high[j+1] <= high[j] (confirm = j+1). sweep_extreme = high[j].
    """
    disp = displacement(bars.o, bars.c, bars.h, bars.l, bars.atr)
    hit = pools["cross"] < BIG
    rows = []
    for side in (1, -1):
        m = hit & (pools["side"] == side)
        if not m.any():
            continue
        df = pd.DataFrame(dict(j=pools["cross"][m], level=pools["level"][m]))
        agg = df.groupby("j")["level"].max() if side == 1 else df.groupby("j")["level"].min()
        j = agg.index.to_numpy().astype(np.int64)
        L = agg.to_numpy()
        j1 = np.minimum(j + 1, bars.n - 1)
        if side == 1:   # buy-side taken -> bearish sweep
            back = bars.c[j] < L
            via_disp = (~back) & (disp[j1] < 0) & (bars.c[j1] < L) & (bars.h[j1] <= bars.h[j]) & (j + 1 < bars.n)
            ext = bars.h[j]
            d = -1
        else:
            back = bars.c[j] > L
            via_disp = (~back) & (disp[j1] > 0) & (bars.c[j1] > L) & (bars.l[j1] >= bars.l[j]) & (j + 1 < bars.n)
            ext = bars.l[j]
            d = 1
        ok = back | via_disp
        rows.append(dict(j=j[ok], confirm=np.where(back, j, j + 1)[ok], level=L[ok],
                         extreme=ext[ok], dir=np.full(ok.sum(), d)))
    out = {k: np.concatenate([r[k] for r in rows]) for k in rows[0]}
    order = np.argsort(out["confirm"], kind="stable")
    return {k: v[order] for k, v in out.items()}


def last_opposite_candle(o, c, start: int, end: int, direction: int) -> int:
    """Order block: last down-close (bullish OB) / up-close (bearish OB) candle in [start, end]."""
    for b in range(end, start - 1, -1):
        if direction == 1 and c[b] < o[b]:
            return b
        if direction == -1 and c[b] > o[b]:
            return b
    return -1


def ote_level(leg_low: float, leg_high: float, direction: int, fib: float = 0.705) -> float:
    if direction == 1:
        return leg_high - fib * (leg_high - leg_low)
    return leg_low + fib * (leg_high - leg_low)


def rolling_trend(close: np.ndarray, window: int, r2_min: float) -> np.ndarray:
    """OLS slope sign of the last `window` closes, 0 where R^2 < r2_min (ranging)."""
    s = pd.Series(close)
    x = pd.Series(np.arange(len(close), dtype=float))
    cov = x.rolling(window).cov(s)
    vx = x.rolling(window).var()
    vy = s.rolling(window).var()
    slope = cov / vx
    r2 = (cov ** 2) / (vx * vy)
    out = np.sign(slope.to_numpy())
    out[~(r2.to_numpy() >= r2_min)] = 0
    return np.nan_to_num(out).astype(np.int64)
