"""Event-driven limit-order simulator on bid candles.

Longs fill at ask (bid + spread) and exit on bid; shorts fill on bid and exit at ask.
SL is checked before TP inside a bar; on the fill bar only the SL is checked.
Outcome codes: 0 no fill, 1 TP, 2 SL, 3 BE, 4 TIME, 5 open at data end (excluded).
"""
from __future__ import annotations

import numpy as np

from .primitives import njit


@njit(cache=True)
def simulate(o, h, l, c, spread, slip, comm, d_arr, place, expire, entry, sl, tp, cancel_lvl,
             be_at, max_hold):
    n = len(o)
    m = len(d_arr)
    fill_i = np.full(m, -1, np.int64)
    end_i = np.full(m, -1, np.int64)
    R = np.zeros(m)
    code = np.zeros(m, np.int64)
    for s in range(m):
        d = d_arr[s]
        e, stop, tgt = entry[s], sl[s], tp[s]
        risk = abs(e - stop)
        k = place[s]
        stop_k = min(expire[s], n)
        filled = -1
        fill_px = 0.0
        end_i[s] = stop_k - 1
        while k < stop_k:
            sp = spread[k]
            if d == 1:
                if l[k] + sp <= e:
                    filled = k
                    fill_px = min(e, o[k] + sp)
                    break
                if h[k] >= tgt or (cancel_lvl[s] == cancel_lvl[s] and h[k] > cancel_lvl[s]) or c[k] < stop:
                    end_i[s] = k
                    break
            else:
                if h[k] >= e:
                    filled = k
                    fill_px = max(e, o[k])
                    break
                if l[k] + sp <= tgt or (cancel_lvl[s] == cancel_lvl[s] and l[k] < cancel_lvl[s]) or c[k] > stop:
                    end_i[s] = k
                    break
            k += 1
        if filled < 0:
            continue
        fill_i[s] = filled
        cur = stop
        be_done = False
        exit_px = 0.0
        res = 5
        last = min(n, filled + max_hold[s] + 1)
        k = filled
        while k < last:
            sp = spread[k]
            if d == 1:
                if l[k] <= cur:
                    exit_px = (cur if o[k] > cur or k == filled else o[k]) - slip
                    res = 3 if be_done else 2
                    break
                if k > filled and h[k] >= tgt:
                    exit_px = tgt if o[k] < tgt else o[k]
                    res = 1
                    break
                if k > filled and be_at[s] > 0 and not be_done and h[k] >= fill_px + be_at[s] * risk:
                    cur = fill_px
                    be_done = True
            else:
                if h[k] + sp >= cur:
                    exit_px = (cur if o[k] + sp < cur or k == filled else o[k] + sp) + slip
                    res = 3 if be_done else 2
                    break
                if k > filled and l[k] + sp <= tgt:
                    exit_px = tgt if o[k] + sp > tgt else o[k] + sp
                    res = 1
                    break
                if k > filled and be_at[s] > 0 and not be_done and l[k] + sp <= fill_px - be_at[s] * risk:
                    cur = fill_px
                    be_done = True
            if k - filled >= max_hold[s]:
                exit_px = c[k] if d == 1 else c[k] + sp
                res = 4
                break
            k += 1
        if res == 5:
            end_i[s] = n - 1
            code[s] = 5
            continue
        end_i[s] = k
        code[s] = res
        R[s] = d * (exit_px - fill_px) / risk - comm / risk
    return fill_i, end_i, R, code


TP_MODES = {"fixed3": (3.0, 0.0), "fixed2": (2.0, 0.0), "fixed1.5": (1.5, 0.0),
            "fixed1.25": (1.25, 0.0), "fixed1": (1.0, 0.0),
            "oppliq": (None, 0.0), "be2_tp3": (3.0, 2.0)}


def targets(setups, mode: str) -> tuple[np.ndarray, np.ndarray]:
    k, be = TP_MODES[mode]
    tp = np.empty(len(setups))
    for n, s in enumerate(setups):
        risk = abs(s.entry - s.sl)
        if k is not None:
            tp[n] = s.entry + s.dir * k * risk
        else:
            lv = [x for x in s.opp if abs(x - s.entry) >= risk]
            tp[n] = lv[0] if lv else s.entry + s.dir * 3.0 * risk   # no pool >= 1R: fall back to 3R
    return tp, np.full(len(setups), be)


def run(cx, setups, mode: str):
    """Simulate every setup independently under one TP mode."""
    if not setups:
        z = np.zeros(0)
        return dict(fill=z.astype(np.int64), end=z.astype(np.int64), R=z, code=z.astype(np.int64), tp=z)
    L = cx.ltf
    spread = cx.inst.spread_px * cx.sess["spread_mult"]
    slip = cx.inst.slip * cx.inst.pip
    comm = cx.inst.commission * cx.inst.pip
    tp, be = targets(setups, mode)
    arr = lambda f, dt=np.float64: np.array([f(s) for s in setups], dtype=dt)  # noqa: E731
    fill, end, R, code = simulate(L.o, L.h, L.l, L.c, spread, slip, comm,
                                  arr(lambda s: s.dir, np.int64), arr(lambda s: s.place, np.int64),
                                  arr(lambda s: s.expire, np.int64), arr(lambda s: s.entry),
                                  arr(lambda s: s.sl), tp, arr(lambda s: s.cancel_lvl), be,
                                  arr(lambda s: s.max_hold, np.int64))
    return dict(fill=fill, end=end, R=R, code=code, tp=tp)
