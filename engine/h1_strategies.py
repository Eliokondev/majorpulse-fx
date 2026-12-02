"""Spec v2: three H1 strategies evaluated on completed H1 candles (07:00–17:00 UTC closes).

S1_BREAKOUT   H1 session breakout + first-pullback continuation   R:R 1.2–2.0
S2_SWEEP      PDH/PDL liquidity sweep reversal                    R:R 1.0–1.8
S3_REVERSION  Bollinger range mean reversion (ADX < 23)           R:R 1.0–1.5

Shared rules: half-spread adverse entry slippage, stops under 6 pips rejected,
unforced runway resolver (target = min(max_rr, 0.92 × available R), reject below
min_rr), breakeven at +1R (+0.5 pip) for targets >= 1.5R.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import config as C
from .signal_engine import Setup


def _prec(meta) -> int:
    return 3 if meta.pip == 0.01 else 5


def resolve_runway(strategy: str, pair: str, direction: int, entry: float, sl: float,
                   barrier: float | None) -> dict | None:
    """Unforced structural R:R. Returns {tp, rr, r_avail} or None (REJECT)."""
    meta = C.PAIRS[pair]
    risk = abs(entry - sl)
    if risk <= 0 or barrier is None or math.isnan(barrier):
        return None
    runway = (barrier - entry) * direction
    if runway <= 0:
        return None
    lo, hi = C.H1_RR[strategy]
    avail = runway / risk
    if avail < lo:
        return None
    target = min(hi, round(avail * C.H1_RUNWAY_FRACTION, 2))
    if target < lo:
        return None
    return dict(tp=entry + direction * target * risk, rr=target, r_avail=round(avail, 3), risk=risk, meta=meta)


def _active_close(t_close: pd.Timestamp) -> bool:
    lo, hi = C.H1_ACTIVE_CLOSE_HOURS
    mins = t_close.hour * 60 + t_close.minute
    return lo * 60 <= mins <= hi * 60


def _setup(pair, strategy, d, row, entry_raw, sl, barrier, barrier_label, tags) -> Setup | None:
    meta = C.PAIRS[pair]
    entry = entry_raw + d * 0.5 * meta.spread_pips * meta.pip     # half-spread adverse slippage
    if abs(entry - sl) / meta.pip < C.H1_MIN_STOP_PIPS:
        return None
    rr = resolve_runway(strategy, pair, d, entry, sl, barrier)
    if rr is None:
        return None
    t_sig = row["t_close"]
    be = rr["rr"] >= C.H1_BE_MIN_TARGET
    label = f"{barrier_label} {barrier:.{_prec(meta)}f} · {rr['r_avail']:.2f}R runway, target 92% → 1:{rr['rr']:.2f}"
    return Setup(
        pair=pair, strategy=strategy, direction=d, session="H1", signal_time=t_sig, entry_type="MARKET",
        entry=float(entry), sl=float(sl), tp=float(rr["tp"]), rr=float(rr["rr"]), tier=f"1:{rr['rr']:.2f}",
        barrier_price=float(barrier), barrier_label=label, breakeven_at_1r=be, fill_deadline=t_sig,
        expiry=t_sig + pd.Timedelta(hours=C.H1_MAX_HOLD_HOURS), tags=list(tags),
        context={"h1_adx": round(float(row["h1_adx"]), 1), "rsi": round(float(row["rsi"]), 1),
                 "strength_diff": None if pd.isna(row.get("sr_diff")) else float(row["sr_diff"]),
                 "r_avail": rr["r_avail"]},
        bar_minutes=60, be_offset_pips=C.H1_BE_OFFSET_PIPS if be else 0.0,
    )


def _dxy_tag(pair: str, row, d: int) -> list[str]:
    meta = C.PAIRS[pair]
    if not meta.is_usd:
        return []
    ok = row["route_long_ok"] if d > 0 else row["route_short_ok"]
    return ["DXY aligned" if ok else "DXY against"]


def s1_breakout(pair, f, ctx, p, start_i, allow_tokyo):
    out = []
    o, h, l, c = (f[k].to_numpy() for k in ("open", "high", "low", "close"))
    atr, ema200 = f["atr"].to_numpy(), f["h1_ema200"].to_numpy()
    ah, al = f["asian_high"].to_numpy(), f["asian_low"].to_numpy()
    sr = f["sr_diff"].to_numpy() if "sr_diff" in f else np.full(len(f), np.nan)
    pdh, pdl = f["pdh"].to_numpy(), f["pdl"].to_numpy()
    sw_hi = f["high"].shift(1).rolling(p["swing_bars"]).max().to_numpy()
    sw_lo = f["low"].shift(1).rolling(p["swing_bars"]).min().to_numpy()
    days = f.index.normalize()
    for i in range(max(start_i, 202), len(f)):
        row = f.iloc[i]
        if not _active_close(row["t_close"]) or math.isnan(ah[i]) or math.isnan(ah[i - 2]):
            continue
        if not (days[i] == days[i - 1] == days[i - 2]):
            continue
        mid = (ah[i] + al[i]) / 2
        for d in (1, -1):
            if d > 0:
                ok = (c[i] > ema200[i] and sr[i] >= p["strength_diff"] and c[i - 2] > ah[i]
                      and l[i - 1] <= c[i - 2] and c[i - 1] > mid and c[i] > h[i - 1])
                sl = min(l[i - 1], l[i]) - p["sl_atr"] * atr[i]
                bar = np.nanmax([pdh[i], sw_hi[i]])
                lab = "max(PDH, 120h swing high)"
            else:
                ok = (c[i] < ema200[i] and sr[i] <= -p["strength_diff"] and c[i - 2] < al[i]
                      and h[i - 1] >= c[i - 2] and c[i - 1] < mid and c[i] < l[i - 1])
                sl = max(h[i - 1], h[i]) + p["sl_atr"] * atr[i]
                bar = np.nanmin([pdl[i], sw_lo[i]])
                lab = "min(PDL, 120h swing low)"
            if not ok:
                continue
            s = _setup(pair, "S1_BREAKOUT", d, row, c[i], sl, bar, lab,
                       ["Asian-range breakout", "First pullback", f"Strength Δ {sr[i]:+.0f}", *_dxy_tag(pair, row, d)])
            if s:
                out.append(s)
    return out


def s2_sweep(pair, f, ctx, p, start_i, allow_tokyo):
    out = []
    o, h, l, c = (f[k].to_numpy() for k in ("open", "high", "low", "close"))
    atr, rsi = f["atr"].to_numpy(), f["rsi"].to_numpy()
    pdh, pdl = f["pdh"].to_numpy(), f["pdl"].to_numpy()
    sw_hi = f["high"].shift(1).rolling(p["swing_bars"]).max().to_numpy()
    sw_lo = f["low"].shift(1).rolling(p["swing_bars"]).min().to_numpy()
    for i in range(max(start_i, 202), len(f)):
        row = f.iloc[i]
        if not _active_close(row["t_close"]) or math.isnan(pdh[i]):
            continue
        rng = h[i] - l[i]
        if rng <= 0:
            continue
        pd_mid = (pdh[i] + pdl[i]) / 2
        upper, lower = h[i] - max(o[i], c[i]), min(o[i], c[i]) - l[i]
        if h[i] > pdh[i] and c[i] < pdh[i] and upper >= p["wick"] * rng and rsi[i] >= p["rsi_sell"]:
            bar, lab = (pdl[i], "PDL") if c[i] > pd_mid else (sw_lo[i], "48h swing low")
            s = _setup(pair, "S2_SWEEP", -1, row, c[i], h[i] + p["sl_atr"] * atr[i], bar, lab,
                       ["PDH sweep", f"RSI {rsi[i]:.0f}", *_dxy_tag(pair, row, -1)])
            if s:
                out.append(s)
        if l[i] < pdl[i] and c[i] > pdl[i] and lower >= p["wick"] * rng and rsi[i] <= p["rsi_buy"]:
            bar, lab = (pdh[i], "PDH") if c[i] < pd_mid else (sw_hi[i], "48h swing high")
            s = _setup(pair, "S2_SWEEP", 1, row, c[i], l[i] - p["sl_atr"] * atr[i], bar, lab,
                       ["PDL sweep", f"RSI {rsi[i]:.0f}", *_dxy_tag(pair, row, 1)])
            if s:
                out.append(s)
    return out


def s3_reversion(pair, f, ctx, p, start_i, allow_tokyo):
    out = []
    h, l, c = (f[k].to_numpy() for k in ("high", "low", "close"))
    atr, rsi, adx = f["atr"].to_numpy(), f["rsi"].to_numpy(), f["h1_adx"].to_numpy()
    up, lo, mid = f["bb_up"].to_numpy(), f["bb_lo"].to_numpy(), f["bb_mid"].to_numpy()
    for i in range(max(start_i, 202), len(f)):
        row = f.iloc[i]
        if not _active_close(row["t_close"]) or not adx[i] < p["adx_max"]:
            continue
        if c[i - 1] < lo[i - 1] and c[i] > lo[i] and rsi[i] < p["rsi_buy"]:
            s = _setup(pair, "S3_REVERSION", 1, row, c[i], min(l[i - 1], l[i]) - p["sl_atr"] * atr[i], mid[i],
                       "H1 20 SMA", [f"ADX {adx[i]:.0f} range", "BB re-entry", *_dxy_tag(pair, row, 1)])
            if s:
                out.append(s)
        if c[i - 1] > up[i - 1] and c[i] < up[i] and rsi[i] > p["rsi_sell"]:
            s = _setup(pair, "S3_REVERSION", -1, row, c[i], max(h[i - 1], h[i]) + p["sl_atr"] * atr[i], mid[i],
                       "H1 20 SMA", [f"ADX {adx[i]:.0f} range", "BB re-entry", *_dxy_tag(pair, row, -1)])
            if s:
                out.append(s)
    return out


STRATEGIES = {"S1_BREAKOUT": s1_breakout, "S2_SWEEP": s2_sweep, "S3_REVERSION": s3_reversion}
