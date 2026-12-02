"""Research candidates: simpler, higher-frequency members of the same three families.

Every candidate reuses the production pieces (features, macro gates, structural
R:R resolver, spread-charged trade walk), so a winner can be promoted into
engine/signal_engine.py without changing how it is measured.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from engine import config as C
from engine import indicators as I
from engine.signal_engine import Setup, _mk, collect_barriers, resolve_rr


def _emit(pair, strat_key, tier_key, d, sess, row, entry, sl, ctx, feats, i, fixed=None, tags=()):
    if fixed is None:
        bars = collect_barriers(pair, ctx, feats, i, d, entry)
        htf = (row["h1_close"] > row["h1_ema50"]) if d > 0 else (row["h1_close"] < row["h1_ema50"])
        rr = resolve_rr(pair, tier_key, d, entry, sl, bars, bool(row["h1_adx"] > 25 or htf))
    else:
        rr = resolve_rr(pair, tier_key, d, entry, sl, [], False, fixed_target=fixed)
    if rr is None:
        return None
    s = _mk(pair, tier_key, d, sess, row["t_close"], "MARKET", entry, sl, rr, row["t_close"], row, list(tags))
    s.context["candidate"] = strat_key
    return s


def gate(row, d, strength, route):
    side = "long" if d > 0 else "short"
    if strength == "spec" and not row[f"trend_{side}_ok"]:
        return False
    if strength == "soft" and not row[f"soft_{side}_ok"]:
        return False
    if strength == "against_soft" and not row[f"soft_{'short' if d > 0 else 'long'}_ok"]:
        return False
    if route and not row[f"route_{side}_ok"]:
        return False
    return True


# --------------------------------------------------------------------------- A family
def sweep_reversal(pair, feats, ctx, p):
    """London/NY sweep of the Asian range that closes back inside; market entry on the
    close, stop beyond the sweep wick. Optional: require a rejection body/wick ratio."""
    out = []
    f = feats
    used = set()
    h, l, o, c, atr = (f[k].to_numpy() for k in ("high", "low", "open", "close", "atr"))
    ah, al, ss = f["asian_high"].to_numpy(), f["asian_low"].to_numpy(), f["session"].to_numpy()
    meta = C.PAIRS[pair]
    for i in range(200, len(f)):
        if ss[i] not in p["sessions"] or math.isnan(ah[i]):
            continue
        rng = h[i] - l[i]
        if rng <= 0:
            continue
        for d in (-1, 1):
            key = (f.index[i].date(), ss[i], d)
            if key in used:
                continue
            if d < 0:
                swept = h[i] > ah[i] and c[i] < ah[i] and (h[i] - max(o[i], c[i])) / rng >= p["wick"]
                ext = h[i]
            else:
                swept = l[i] < al[i] and c[i] > al[i] and (min(o[i], c[i]) - l[i]) / rng >= p["wick"]
                ext = l[i]
            if not swept:
                continue
            used.add(key)
            row = f.iloc[i]
            if p["adx_max"] and row["h1_adx"] > p["adx_max"]:
                continue
            if not gate(row, d, p["strength"], p["route"]):
                continue
            sl = ext - d * (meta.sl_buffer_a * meta.pip + p["sl_atr"] * atr[i])
            s = _emit(pair, "sweep_reversal", "A", d, ss[i], row, c[i], sl, ctx, f, i, tags=["Asian sweep"])
            if s:
                out.append(s)
    return out


# --------------------------------------------------------------------------- B family
def h1_pullback(pair, feats, ctx, p):
    """H4+H1 trend, M15 pullback that tags the 20 EMA, entry on a decisive M15 close
    back in trend direction. One per session."""
    f = feats
    out, used = [], set()
    h4 = ctx.h4[pair]
    h4s = I.align_htf(I.htf_trend_state(h4).rename("s"), f.index, 240)["s"].fillna(0).to_numpy()
    up = (f["h1_close"] > f["h1_ema50"]) & (f["h1_ema50"] > f["h1_ema200"]) & (f["h1_adx"] > p["adx_min"])
    dn = (f["h1_close"] < f["h1_ema50"]) & (f["h1_ema50"] < f["h1_ema200"]) & (f["h1_adx"] > p["adx_min"])
    tag_up = f["low"].rolling(p["look"]).min() <= f["ema20"]
    tag_dn = f["high"].rolling(p["look"]).max() >= f["ema20"]
    rng = (f["high"] - f["low"]).replace(0, np.nan)
    bull = (f["close"] > f["open"]) & ((f["close"] - f["open"]) / rng >= p["body"]) & (f["close"] > f["ema20"])
    bear = (f["close"] < f["open"]) & ((f["open"] - f["close"]) / rng >= p["body"]) & (f["close"] < f["ema20"])
    above50 = f["low"].rolling(p["look"]).min() >= f["ema50"] - p["tol"] * f["atr"]
    below50 = f["high"].rolling(p["look"]).max() <= f["ema50"] + p["tol"] * f["atr"]
    longs = (up & tag_up & bull & above50).to_numpy() & (h4s >= (1 if p["h4"] else -1))
    shorts = (dn & tag_dn & bear & below50).to_numpy() & (h4s <= (-1 if p["h4"] else 1))
    for d, sig in ((1, longs), (-1, shorts)):
        for i in np.flatnonzero(sig):
            if i < 200:
                continue
            row = f.iloc[i]
            sess = row["session"]
            if sess not in p["sessions"]:
                continue
            key = (f.index[i].date(), sess)
            if key in used or not gate(row, d, p["strength"], p["route"]):
                continue
            look = f.iloc[max(0, i - p["look"]):i + 1]
            swing = look["low"].min() if d > 0 else look["high"].max()
            entry = row["close"]
            dist = max(abs(entry - swing) + p["sl_atr"] * row["atr"], 0.8 * row["atr"])
            s = _emit(pair, "h1_pullback", "B", d, sess, row, entry, entry - d * dist, ctx, f, i, tags=["EMA pullback"])
            if s:
                out.append(s)
                used.add(key)
    return out


# --------------------------------------------------------------------------- C family
def band_reentry(pair, feats, ctx, p):
    """Range regime (H1 ADX low): M15 closes outside BB(20,dev) then the next bar closes
    back inside; target the 20 SMA, stop beyond the excursion."""
    f = feats
    out, used = [], set()
    bb = I.bollinger(f["close"], 20, p["dev"])
    up, lo = bb["upper"], bb["lower"]
    regime = f["h1_adx"] < p["adx_max"]
    out_up = f["close"].shift(1) > up.shift(1)
    out_dn = f["close"].shift(1) < lo.shift(1)
    shorts = (regime & out_up & (f["close"] < up) & (f["rsi"].shift(1) > p["rsi"])).to_numpy()
    longs = (regime & out_dn & (f["close"] > lo) & (f["rsi"].shift(1) < 100 - p["rsi"])).to_numpy()
    for d, sig in ((1, longs), (-1, shorts)):
        for i in np.flatnonzero(sig):
            if i < 200:
                continue
            row = f.iloc[i]
            sess = row["session"]
            if sess not in p["sessions"]:
                continue
            key = (f.index[i].date(), sess, d)
            if key in used:
                continue
            if p["route"] and not row["route_long_ok" if d > 0 else "route_short_ok"]:
                continue
            ext = min(f["low"].iloc[i - 1], f["low"].iloc[i]) if d > 0 else max(f["high"].iloc[i - 1], f["high"].iloc[i])
            sl = ext - d * p["sl_atr"] * row["atr"]
            s = _emit(pair, "band_reentry", "C", d, sess, row, row["close"], sl, ctx, f, i,
                      fixed=(row["bb_mid"] if p["dev"] == 2.2 else bb["mid"].iloc[i], "Middle BB (20 SMA)"),
                      tags=["BB re-entry"])
            if s:
                out.append(s)
                used.add(key)
    return out


# --------------------------------------------------------------------------- E family
def rsi2_pullback(pair, feats, ctx, p):
    """Connors-style short-term exhaustion inside an H1 trend: RSI(2) dips below a
    threshold (optionally confirmed by a bar closing back in trend direction)."""
    f = feats
    out, used = [], set()
    tfm = f.attrs.get("tf_min", 15)
    h4s = I.align_htf(I.htf_trend_state(ctx.h4[pair]).rename("s"), f.index, 240, tfm)["s"].fillna(0).to_numpy()
    up = ((f["h1_close"] > f["h1_ema50"]) & (f["h1_ema50"] > f["h1_ema200"]) & (f["h1_adx"] > 20)).to_numpy()
    dn = ((f["h1_close"] < f["h1_ema50"]) & (f["h1_ema50"] < f["h1_ema200"]) & (f["h1_adx"] > 20)).to_numpy()
    r2 = f["rsi2"]
    if p["confirm"]:
        lsig = (r2.shift(1) < p["th"]) & (f["close"] > f["open"])
        ssig = (r2.shift(1) > 100 - p["th"]) & (f["close"] < f["open"])
    else:
        lsig, ssig = r2 < p["th"], r2 > 100 - p["th"]
    longs = lsig.to_numpy() & up & (h4s >= (1 if p["h4"] else -1))
    shorts = ssig.to_numpy() & dn & (h4s <= (-1 if p["h4"] else 1))
    for d, sig in ((1, longs), (-1, shorts)):
        for i in np.flatnonzero(sig):
            if i < 200:
                continue
            row = f.iloc[i]
            sess = row["session"]
            if sess not in p["sessions"]:
                continue
            key = (f.index[i].date(), sess)
            if key in used:
                continue
            win = f.iloc[max(0, i - 5):i + 1]
            swing = win["low"].min() if d > 0 else win["high"].max()
            entry = row["close"]
            dist = max(abs(entry - swing) + 0.2 * row["atr"], p["sl_atr"] * row["atr"])
            s_ = _emit(pair, "rsi2_pullback", "E", d, sess, row, entry, entry - d * dist, ctx, f, i, tags=["RSI(2) pullback"])
            if s_:
                out.append(s_)
                used.add(key)
    return out


CANDIDATES = {"sweep_reversal": sweep_reversal, "h1_pullback": h1_pullback, "band_reentry": band_reentry,
              "rsi2_pullback": rsi2_pullback}

LN = ("LONDON", "NY")
TFS = ("M15", "M30")
CAPS = (0.8, 1.0, 1.2, None)          # None = largest tier the structure allows
GRIDS = {
    "sweep_reversal": [dict(tf=tf, sessions=LN, wick=w, adx_max=0, strength="off", route=r, sl_atr=sl)
                       for tf in TFS for w in (0.4, 0.6) for r in (False, True) for sl in (0.0, 0.3)],
    "h1_pullback": [dict(tf=tf, sessions=LN, adx_min=25, look=4, body=b, tol=0.3, h4=h4, strength="off", route=True,
                         sl_atr=sl) for tf in TFS for b in (0.5, 0.6) for h4 in (True, False) for sl in (0.2, 0.5)],
    "band_reentry": [dict(tf=tf, sessions=LN, dev=dv, adx_max=a, rsi=60, route=False, sl_atr=sl)
                     for tf in TFS for dv in (2.0, 2.2) for a in (18, 22) for sl in (0.3, 0.6)],
    "rsi2_pullback": [dict(tf=tf, sessions=LN, th=th, h4=h4, sl_atr=sl, confirm=c)
                      for tf in TFS for th in (5, 10) for h4 in (True, False) for sl in (0.8,) for c in (False, True)],
}
