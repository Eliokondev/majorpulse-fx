"""Setup generators for round-7 models M1-M4 and the SMT/DXY overlay (M5).

A setup is a pending limit order: it is live from entry-TF bar `place` (the bar after the
trigger bar closed) until `expire`. All inputs are read at or before the trigger bar's
close; see EXPLORATORY_R7.md for the rules.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import primitives as P
from .data import INSTRUMENTS, Bars, resample_ny, session_arrays

NS_MIN = 60 * 10**9
NS_DAY = 24 * 60 * NS_MIN


@dataclass
class Setup:
    sym: str
    model: str
    gen: str            # generation variant (e.g. "M2|OB")
    dir: int
    place: int          # entry-TF bar index from which the limit is live
    expire: int
    entry: float
    sl: float
    opp: tuple          # opposing liquidity levels beyond entry, nearest first
    kz: bool
    news: bool
    session: str
    max_hold: int
    cancel_lvl: float = np.nan
    smt: bool = True
    meta: dict = field(default_factory=dict)


class SymbolCtx:
    """All bars one symbol needs for one entry TF (entry TF, 15M, 4H, daily)."""

    def __init__(self, sym: str, ltf_df: pd.DataFrame, tf: int, m15_df: pd.DataFrame):
        self.sym = sym
        self.inst = INSTRUMENTS[sym]
        self.tf = tf
        self.ltf = Bars(ltf_df, tf)
        self.m15 = self.ltf if tf == 15 else Bars(m15_df, 15)
        self.h4 = resample_ny(m15_df, 15, "4h")
        self.d1 = resample_ny(m15_df, 15, "1D")
        self.sess = session_arrays(ltf_df.index, self.inst.asian_ok)
        self.sess15 = self.sess if tf == 15 else session_arrays(m15_df.index, self.inst.asian_ok)
        self.bars_per_h = 60 // tf
        self.ltf_fvg = P.fvgs(self.ltf.h, self.ltf.l)
        self.ltf_pools = P.liquidity_pools(self.ltf, self.sess, 2, 24 * self.bars_per_h)
        self.m15_pools = self.ltf_pools if tf == 15 else P.liquidity_pools(self.m15, self.sess15, 2, 96)
        self.h4_piv = P.pivots(self.h4.h, self.h4.l, 3)
        self.d1_piv = P.pivots(self.d1.h, self.d1.l, 3)
        for piv, b in ((self.h4_piv, self.h4), (self.d1_piv, self.d1)):
            piv["ph_cross"] = P.first_cross(b.h, b.l, piv["ph_conf"] + 1, piv["ph_lvl"], np.ones(len(piv["ph"])), 400)
            piv["pl_cross"] = P.first_cross(b.h, b.l, piv["pl_conf"] + 1, piv["pl_lvl"], -np.ones(len(piv["pl"])), 400)

    # ------------------------------------------------------------ helpers
    def ltf_at(self, t_ns) -> int:
        """First entry-TF bar whose open time is >= t_ns."""
        return int(np.searchsorted(self.ltf.t, t_ns, side="left"))

    def close_ns(self, i: int) -> int:
        return int(self.ltf.t[i] + self.tf * NS_MIN)

    def buf(self, i: int) -> float:
        return 0.1 * self.ltf.atr[i]

    def min_risk(self) -> float:
        return 2.0 * self.inst.spread_px

    def opp_levels(self, pools: dict, now: int, d: int, entry: float) -> tuple:
        alive = (pools["avail"] <= now) & (now < pools["die"]) & (pools["cross"] > now) & (pools["side"] == d)
        lv = pools["level"][alive]
        lv = lv[(lv - entry) * d > 0]
        return tuple(sorted(lv, key=lambda x: abs(x - entry)))

    def make(self, model, gen, d, place, expire, entry, sl, opp, max_hold, cancel_lvl=np.nan,
             trig=None, meta=None) -> Setup | None:
        if place > self.ltf.n or not np.isfinite(entry) or not np.isfinite(sl):
            return None
        if (entry - sl) * d < self.min_risk():
            return None
        trig = place - 1 if trig is None else trig
        return Setup(self.sym, model, gen, d, place, max(place, min(expire, self.ltf.n)), float(entry), float(sl), opp,
                     bool(self.sess["kz"][trig]), bool(self.sess["news"][trig]), str(self.sess["label"][trig]),
                     max_hold, cancel_lvl, True, meta or {})


# ================================================================ M1
def m1_setups(cx: SymbolCtx, select: str) -> list[Setup]:
    h4, L = cx.h4, cx.ltf
    f = P.fvgs(h4.h, h4.l)
    keep = f["valid"] & (f["usable"] < h4.n)
    f = {k: v[keep] for k, v in f.items()}
    vis = h4.vis[f["usable"]]
    s0 = np.searchsorted(L.t, vis, side="left").astype(np.int64)
    horizon = 10 * 24 * cx.bars_per_h        # a 4H FVG stays in play for ~60 4H bars
    lvl = np.where(f["dir"] == 1, f["top"], f["bottom"])
    tap = P._first_touch(L.h, L.l, s0, lvl.astype(np.float64), f["dir"].astype(np.int64), horizon)
    K = 2 * cx.bars_per_h
    win = 16 * cx.bars_per_h
    lf = cx.ltf_fvg
    out = []
    for k in np.where(tap < P.BIG)[0]:
        j = int(tap[k])
        d = int(f["dir"][k])
        # zone is a supply (bearish FVG -> short) or demand (bullish FVG -> long) zone
        if select == "extreme":
            same = (f["dir"] == d) & (vis <= L.t[j]) & (tap > j) & (f["bar"] >= f["bar"][k] - 60)
            if d == -1 and (f["top"][same] > f["top"][k]).any():
                continue
            if d == 1 and (f["bottom"][same] < f["bottom"][k]).any():
                continue
        top, bot = f["top"][k], f["bottom"][k]
        end = min(L.n, j + win)
        dead, inside = end, 0
        for m in range(j, end):
            cm = L.c[m]
            if (d == -1 and cm > top) or (d == 1 and cm < bot):
                dead = m
                break
            inside = inside + 1 if bot <= cm <= top else 0
            if inside > K:
                dead = m
                break
        # first LTF FVG in the zone's direction formed after the tap, usable before death
        lo = np.searchsorted(lf["bar"], j + 2, side="left")
        hi = np.searchsorted(lf["bar"], dead, side="left")
        for q in range(lo, hi):
            if lf["dir"][q] != d or not lf["valid"][q] or lf["usable"][q] >= dead:
                continue
            i = int(lf["bar"][q])
            u = i + 1
            if d == -1:
                entry = lf["bottom"][q]
                sl = L.h[j:i + 1].max() + cx.buf(u)
                if L.c[u] >= entry:
                    break
            else:
                entry = lf["top"][q]
                sl = L.l[j:i + 1].min() - cx.buf(u)
                if L.c[u] <= entry:
                    break
            opp = cx.opp_levels(cx.ltf_pools, u, -d, entry)
            s = cx.make("M1", f"M1|{select}", d, u + 1, u + 1 + 8 * cx.bars_per_h, entry, sl, opp,
                        5 * 24 * cx.bars_per_h,
                        meta=dict(htf_zone=("4H_FVG", float(top), float(bot)),
                                  ltf_zone=(f"{cx.tf}M_FVG", float(lf["top"][q]), float(lf["bottom"][q]))))
            if s:
                out.append(s)
            break
    return out


# ================================================================ M2
def _htf_bias(cx: SymbolCtx, t_ns: int, price: float) -> int:
    levels_up, levels_dn = [], []
    for piv, b, look in ((cx.h4_piv, cx.h4, 30), (cx.d1_piv, cx.d1, 20)):
        v = int(b.idx_visible(t_ns))
        if v < 0:
            continue
        mh = (piv["ph_conf"] <= v) & (piv["ph"] >= v - look) & (piv["ph_cross"] > v)
        ml = (piv["pl_conf"] <= v) & (piv["pl"] >= v - look) & (piv["pl_cross"] > v)
        levels_up += list(piv["ph_lvl"][mh])
        levels_dn += list(piv["pl_lvl"][ml])
    up = [x for x in levels_up + levels_dn if x > price]
    dn = [x for x in levels_up + levels_dn if x < price]
    if not up and not dn:
        return 0
    du = min(up) - price if up else np.inf
    dd = price - max(dn) if dn else np.inf
    return 1 if du < dd else -1


def m2_setups(cx: SymbolCtx, entry_type: str) -> list[Setup]:
    L = cx.ltf
    sw = P.sweeps(L, cx.ltf_pools)
    lf = cx.ltf_fvg
    out = []
    for n in range(len(sw["j"])):
        j, q, d, ext = int(sw["j"][n]), int(sw["confirm"][n]), int(sw["dir"][n]), float(sw["extreme"][n])
        bias = _htf_bias(cx, cx.close_ns(q), L.c[q])
        if bias != d:          # sweep against the bias (e.g. sell-side taken while the magnet is above) -> trade toward the magnet
            continue
        lo = np.searchsorted(lf["bar"], j + 2, side="left")
        hi = np.searchsorted(lf["bar"], q + 7, side="left")
        for r in range(lo, hi):
            if lf["dir"][r] != d or not lf["valid"][r]:
                continue
            i = int(lf["bar"][r])
            u = i + 1
            if u <= q:
                continue
            if entry_type == "FVG":
                entry = lf["top"][r] if d == 1 else lf["bottom"][r]
            elif entry_type == "OB":
                ext_bar = j + int(np.argmin(L.l[j:i + 1]) if d == 1 else np.argmax(L.h[j:i + 1]))
                b = P.last_opposite_candle(L.o, L.c, max(0, ext_bar - 3), ext_bar, d)
                if b < 0:
                    break
                entry = L.h[b] if d == 1 else L.l[b]
            else:  # OTE
                hi_leg = L.h[j:u + 1].max() if d == 1 else ext
                lo_leg = ext if d == 1 else L.l[j:u + 1].min()
                entry = P.ote_level(lo_leg, hi_leg, d)
            sl = ext - cx.buf(u) if d == 1 else ext + cx.buf(u)
            if (L.c[u] - entry) * d <= 0:
                break
            opp = cx.opp_levels(cx.ltf_pools, u, d, entry)
            s = cx.make("M2", f"M2|{entry_type}", d, u + 1, u + 1 + 8 * cx.bars_per_h, entry, sl, opp,
                        5 * 24 * cx.bars_per_h,
                        meta=dict(sweep_level=float(sw["level"][n]), sweep_extreme=ext,
                                  ltf_zone=(f"{cx.tf}M_FVG", float(lf["top"][r]), float(lf["bottom"][r]))))
            if s:
                out.append(s)
            break
    return out


# ================================================================ M3
def m3_setups(cx: SymbolCtx) -> list[Setup]:
    M, L = cx.m15, cx.ltf
    trend = P.rolling_trend(M.c, 960, 0.30)
    sw = P.sweeps(M, cx.m15_pools)
    lf = cx.ltf_fvg
    out = []
    for n in range(len(sw["j"])):
        j, q, d, ext = int(sw["j"][n]), int(sw["confirm"][n]), int(sw["dir"][n]), float(sw["extreme"][n])
        if trend[q] != d:      # uptrend -> bullish sweep (dip below sell-side) -> long
            continue
        t_conf = int(M.t[q] + 15 * NS_MIN)
        lj = cx.ltf_at(int(M.t[j]))
        lo = np.searchsorted(lf["bar"], lj + 2, side="left")
        t_end = t_conf + 60 * NS_MIN
        for r in range(lo, len(lf["bar"])):
            i = int(lf["bar"][r])
            u = i + 1
            u_close = cx.close_ns(u) if u < L.n else P.BIG
            if u_close > t_end:
                break
            if lf["dir"][r] != d or not lf["valid"][r]:
                continue
            place = cx.ltf_at(max(u_close, t_conf))
            if place > L.n:
                break
            entry = lf["top"][r] if d == 1 else lf["bottom"][r]
            if (L.c[place - 1] - entry) * d <= 0:
                continue
            sl = ext - cx.buf(place - 1) if d == 1 else ext + cx.buf(place - 1)
            opp = cx.opp_levels(cx.m15_pools, q, d, entry)
            s = cx.make("M3", "M3", d, place, place + 8 * cx.bars_per_h, entry, sl, opp,
                        5 * 24 * cx.bars_per_h, trig=place - 1,
                        meta=dict(sweep_level=float(sw["level"][n]), sweep_extreme=ext,
                                  ltf_zone=(f"{cx.tf}M_FVG", float(lf["top"][r]), float(lf["bottom"][r]))))
            if s:
                out.append(s)
            break
    return out


# ================================================================ M4
def swing_trend_at(piv: dict, v: int) -> int:
    """+1 HH+HL, -1 LH+LL, 0 otherwise, from pivots confirmed by bar v."""
    ph = piv["ph_lvl"][piv["ph_conf"] <= v]
    pl = piv["pl_lvl"][piv["pl_conf"] <= v]
    if len(ph) < 2 or len(pl) < 2:
        return 0
    if ph[-1] > ph[-2] and pl[-1] > pl[-2]:
        return 1
    if ph[-1] < ph[-2] and pl[-1] < pl[-2]:
        return -1
    return 0


def m4_setups(cx: SymbolCtx) -> list[Setup]:
    H, L, piv = cx.h4, cx.ltf, cx.h4_piv
    out = []
    events = [(int(c), 1, k) for k, c in enumerate(piv["ph_conf"])] + \
             [(int(c), -1, k) for k, c in enumerate(piv["pl_conf"])]
    for cf, kind, k in sorted(events):
        tr = swing_trend_at(piv, cf)
        if tr == 0 or tr != kind:
            continue        # longs on a new confirmed high in an uptrend; shorts on a new low in a downtrend
        if kind == 1:
            hb, H_ = int(piv["ph"][k]), float(piv["ph_lvl"][k])
            prior = piv["pl"] < hb
            prior &= piv["pl_conf"] <= cf
            if not prior.any():
                continue
            L_ = float(piv["pl_lvl"][prior][-1])
            d, ext_far, leg_ext = 1, L_, H_
        else:
            lb, L_ = int(piv["pl"][k]), float(piv["pl_lvl"][k])
            prior = (piv["ph"] < lb) & (piv["ph_conf"] <= cf)
            if not prior.any():
                continue
            H_ = float(piv["ph_lvl"][prior][-1])
            d, ext_far, leg_ext = -1, H_, L_
        if H_ <= L_:
            continue
        entry = P.ote_level(L_, H_, d)
        sl = ext_far - 0.1 * H.atr[cf] * d
        # resting multi-week liquidity beyond the leg extreme
        now_t = H.vis[cf]
        old = H.t <= now_t - 14 * NS_DAY
        if d == 1:
            m = (piv["ph_lvl"] > H_) & (piv["ph_cross"] > cf) & (piv["ph"] >= cf - 120) & old[piv["ph"]] & (piv["ph_conf"] <= cf)
            pools = np.sort(piv["ph_lvl"][m])
        else:
            m = (piv["pl_lvl"] < L_) & (piv["pl_cross"] > cf) & (piv["pl"] >= cf - 120) & old[piv["pl"]] & (piv["pl_conf"] <= cf)
            pools = np.sort(piv["pl_lvl"][m])[::-1]
        if len(pools) == 0:
            continue
        if (H.c[cf] - entry) * d <= 0:
            continue
        place = cx.ltf_at(int(now_t))
        exp_t = H.vis[min(cf + 30, H.n - 1)]
        expire = cx.ltf_at(int(exp_t))
        s = cx.make("M4", "M4", d, place, expire, entry, sl, tuple(pools), 20 * 24 * cx.bars_per_h,
                    cancel_lvl=leg_ext, trig=max(place - 1, 0),
                    meta=dict(leg=(L_, H_), htf_pool=float(pools[0])))
        if s:
            s.kz, s.news, s.session = True, False, "HTF"
            out.append(s)
    return out


# ================================================================ M5 overlay
class SMT:
    """SMT (relative strength of USD majors) and DXY swing-trend gate."""

    MAJORS = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD"]

    def __init__(self, m15: dict[str, pd.DataFrame], dxy_m15: pd.DataFrame | None = None):
        self.d1 = {s: resample_ny(m15[s], 15, "1D") for s in self.MAJORS if s in m15}
        if dxy_m15 is None:
            w = {"EURUSD": -0.576, "USDJPY": 0.136, "GBPUSD": -0.119, "USDCAD": 0.091, "USDCHF": 0.036}
            closes = pd.concat({s: m15[s]["close"] for s in w}, axis=1, join="inner")
            logd = sum(np.log(closes[s]) * wt for s, wt in w.items())
            px = np.exp(logd)
            dxy_m15 = pd.DataFrame(dict(open=px, high=px, low=px, close=px))
        self.dxy4 = resample_ny(dxy_m15, 15, "4h")
        piv = P.pivots(self.dxy4.h, self.dxy4.l, 3)
        self.dxy_trend = np.array([swing_trend_at(piv, v) for v in range(self.dxy4.n)])

    def dxy_at(self, t_ns: int) -> int:
        v = int(self.dxy4.idx_visible(t_ns))
        return int(self.dxy_trend[v]) if v >= 0 else 0

    def ok(self, sym: str, d: int, t_ns: int) -> tuple[bool, str]:
        if sym in self.MAJORS and len(self.d1) == 4:
            ch = {}
            for s, b in self.d1.items():
                v = int(b.idx_visible(t_ns))
                if v < 5:
                    return True, ""
                ch[s] = b.c[v] / b.c[v - 5] - 1
            strongest = max(ch, key=ch.get)
            weakest = min(ch, key=ch.get)
            if sym == strongest and d == -1:
                return False, "SMT_STRONGEST"
            if sym == weakest and d == 1:
                return False, "SMT_WEAKEST"
            return True, ""
        if sym in ("USDJPY", "XAUUSD"):
            tr = self.dxy_at(t_ns)
            if tr == 0:
                return True, "DXY_RANGING"
            against = (d == -tr) if sym == "USDJPY" else (d == tr)
            tag = "DXY_BULLISH_BIAS" if tr == 1 else "DXY_BEARISH_BIAS"
            return (not against), tag
        return True, ""
