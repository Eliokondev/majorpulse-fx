"""Trade simulator and purged walk-forward splitter.

Simulation rules (all conservative):
- Entry at the open of the bar after the signal bar (plus `delay` bars for stress tests).
- If one bar's [low, high] contains both the stop and the target, the trade is a LOSS.
- A bar that opens beyond the stop exits at that open (gap loss larger than 1R). A bar
  that opens beyond the target exits at the target (no gap windfall).
- No hit within `max_hold` bars: exit at the last bar's close (EXPIRED, partial R).
- Not enough future bars to finish: UNRESOLVED, excluded from every statistic.
- Delayed entries keep the levels published at signal time. If price has already passed
  the stop or the target by the delayed entry, the trade is not taken and scores 0R.
- Costs are a round-trip fraction of entry price, converted to R with the stop distance.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl

WIN, LOSS, EXPIRED, UNRESOLVED, SKIPPED = 1, 0, 2, -1, 3


@dataclass
class SimResult:
    outcome: np.ndarray   # WIN / LOSS / EXPIRED / UNRESOLVED / SKIPPED
    exit_idx: np.ndarray  # bar index of exit (or -1)
    entry: np.ndarray
    gross_r: np.ndarray   # in units of the stop distance measured from the *undelayed* entry


def simulate(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, signal_idx: np.ndarray,
             direction: np.ndarray, stop_dist: np.ndarray, reward: float, max_hold: int, delay: int = 0) -> SimResult:
    n_bars = o.shape[0]
    n = signal_idx.shape[0]
    base_entry_idx = signal_idx + 1
    entry_idx = base_entry_idx + delay
    d = direction.astype(float)
    outcome = np.full(n, UNRESOLVED, dtype=np.int8)
    exit_idx = np.full(n, -1, dtype=np.int64)
    gross = np.full(n, np.nan)
    entry = np.full(n, np.nan)
    if n == 0:
        return SimResult(outcome, exit_idx, entry, gross)

    valid_base = base_entry_idx < n_bars
    e0 = np.where(valid_base, o[np.minimum(base_entry_idx, n_bars - 1)], np.nan)
    sl = e0 - d * stop_dist
    tp = e0 + d * reward * stop_dist

    has_entry = entry_idx < n_bars
    e = np.where(has_entry, o[np.minimum(entry_idx, n_bars - 1)], np.nan)
    entry[:] = e

    if delay > 0:
        passed_sl = has_entry & (d * (e - sl) <= 0)
        passed_tp = has_entry & (d * (e - tp) >= 0)
        skipped = passed_sl | passed_tp
        outcome[skipped] = SKIPPED
        gross[skipped] = 0.0
    else:
        skipped = np.zeros(n, dtype=bool)

    live = has_entry & ~skipped & valid_base
    offsets = np.arange(max_hold)
    idx = entry_idx[:, None] + offsets[None, :]
    in_range = idx < n_bars
    idx_c = np.minimum(idx, n_bars - 1)
    H, L, O, C = h[idx_c], l[idx_c], o[idx_c], c[idx_c]
    dd = d[:, None]
    sl_hit = in_range & np.where(dd > 0, L <= sl[:, None], H >= sl[:, None])
    tp_hit = in_range & np.where(dd > 0, H >= tp[:, None], L <= tp[:, None])
    big = max_hold + 1
    first_sl = np.where(sl_hit.any(axis=1), sl_hit.argmax(axis=1), big)
    first_tp = np.where(tp_hit.any(axis=1), tp_hit.argmax(axis=1), big)

    loss = live & (first_sl <= first_tp) & (first_sl < big)
    win = live & (first_tp < first_sl)
    full_window = in_range[:, -1]
    expired = live & ~loss & ~win & full_window

    rows = np.arange(n)
    if loss.any():
        j = first_sl[loss]
        bar_open = O[rows[loss], j]
        gap = (d[loss] * (bar_open - sl[loss]) < 0) & (j > 0)
        px = np.where(gap, bar_open, sl[loss])
        gross[loss] = d[loss] * (px - e[loss]) / stop_dist[loss]
        outcome[loss] = LOSS
        exit_idx[loss] = entry_idx[loss] + j
    if win.any():
        j = first_tp[win]
        gross[win] = d[win] * (tp[win] - e[win]) / stop_dist[win]
        outcome[win] = WIN
        exit_idx[win] = entry_idx[win] + j
    if expired.any():
        gross[expired] = d[expired] * (C[rows[expired], -1] - e[expired]) / stop_dist[expired]
        outcome[expired] = EXPIRED
        exit_idx[expired] = entry_idx[expired] + max_hold - 1
    return SimResult(outcome, exit_idx, entry, gross)


def cost_r(entry: np.ndarray, stop_dist: np.ndarray, cost_pct: np.ndarray, multiplier: float = 1.0) -> np.ndarray:
    return multiplier * cost_pct * entry / stop_dist


def non_overlapping(df: pl.DataFrame, group_cols: list[str], idx_col: str = "bar_idx", exit_col: str = "exit_idx") -> pl.DataFrame:
    """Keep a trade only if the previous kept trade in its group has already exited."""
    if df.height == 0:
        return df
    d = df.sort(group_cols + [idx_col]).with_row_index("_r")
    keep = np.zeros(d.height, dtype=bool)
    groups = d.select(group_cols).to_numpy()
    sig = d[idx_col].to_numpy()
    ex = d[exit_col].to_numpy()
    last_key, last_exit = None, -1
    for i in range(d.height):
        key = tuple(groups[i])
        if key != last_key:
            last_key, last_exit = key, -1
        if sig[i] > last_exit:
            keep[i] = True
            last_exit = ex[i]
    return d.filter(pl.Series(keep)).drop("_r")


@dataclass
class Fold:
    k: int
    test_start: int
    test_end: int
    train_mask: np.ndarray
    fit_mask: np.ndarray
    cal_mask: np.ndarray
    test_mask: np.ndarray


def purged_walk_forward(signal_ts: np.ndarray, exit_ts: np.ndarray, n_folds: int, min_train_fraction: float,
                        embargo_ms: int, calibration_fraction: float) -> list[Fold]:
    """Expanding-window folds over time.

    Train rows must have *exited* at least `embargo_ms` before the test window opens, so no
    training label overlaps the test period. Inside the train window the latest
    `calibration_fraction` of signal time is held out for isotonic calibration, with the
    same purge between the fitting rows and the calibration rows.
    """
    t0, t1 = int(signal_ts.min()), int(signal_ts.max()) + 1
    start = t0 + int((t1 - t0) * min_train_fraction)
    edges = np.linspace(start, t1, n_folds + 1).astype(np.int64)
    folds = []
    for k in range(n_folds):
        ts_, te = int(edges[k]), int(edges[k + 1])
        train = exit_ts < ts_ - embargo_ms
        test = (signal_ts >= ts_) & (signal_ts < te)
        if train.sum() == 0 or test.sum() == 0:
            continue
        tr_times = signal_ts[train]
        cal_start = int(np.quantile(tr_times, 1 - calibration_fraction))
        cal = train & (signal_ts >= cal_start)
        fit = train & (exit_ts < cal_start - embargo_ms)
        folds.append(Fold(k, ts_, te, train, fit, cal, test))
    return folds
