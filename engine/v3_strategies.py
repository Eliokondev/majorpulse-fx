"""Spec v3 (research round 3) strategy families, exactly as pre-registered in
research/PREREGISTRATION.md. One fixed parameter set per variant, applied to every pair.

T1–T4  Daily trend continuation with H1 pullback entries        R:R 1.0/1.3 – 2.0
F1–F3  WM/Reuters 4 pm London fix reversal                      R:R 1.0 – 2.0
SE1    Local-hours seasonality: sell Europe during Europe-only hours
SE2    Local-hours seasonality: buy non-Americas during Americas-only hours

Shared rules: closed bars only (HTF via align_htf), entry = close ± 0.5 × spread (adverse),
stop < 6 pips or > 3 × ATR14(H1) rejected, target = min(max R:R, 0.92 × structural runway) and
rejected below the minimum (never forced past the nearest barrier), breakeven (+0.5 pip) at +1R
for targets ≥ 1.5R, trades walked on M15 bid bars with the stop assumed first.
"""
from __future__ import annotations

import math
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import config as C
from . import indicators as I
from .signal_engine import Setup, collect_barriers

LONDON = ZoneInfo("Europe/London")
REGION = {"EUR": "EU", "GBP": "EU", "CHF": "EU", "USD": "AM", "CAD": "AM", "JPY": "AP", "AUD": "AP", "NZD": "AP"}


def _prec(meta) -> int:
    return 3 if meta.pip == 0.01 else 5


# --------------------------------------------------------------------------- shared helpers
def resolve_v3(pair: str, direction: int, entry: float, sl: float, barrier: float | None,
               rr_lo: float, rr_hi: float) -> dict | None:
    """Unforced structural target. barrier=None means no opposing structure in the lookback."""
    risk = abs(entry - sl)
    if risk <= 0:
        return None
    if barrier is None:
        return dict(rr=rr_hi, r_avail=math.inf, tp=entry + direction * rr_hi * risk)
    runway = (barrier - entry) * direction
    if runway <= 0:
        return None
    avail = runway / risk
    target = min(rr_hi, round(avail * C.H1_RUNWAY_FRACTION, 2))
    if target < rr_lo:
        return None
    return dict(rr=target, r_avail=avail, tp=entry + direction * target * risk)


def _nearest(barriers: list[tuple[float, str]], entry: float) -> tuple[float | None, str]:
    if not barriers:
        return None, "No opposing structure in lookback"
    return min(barriers, key=lambda x: abs(x[0] - entry))


def make_setup(pair, strategy, d, t_sig, close, sl, barrier, barrier_label, rr_lo, rr_hi, expiry,
               atr_h1, tags, session="H1", context=None) -> Setup | None:
    meta = C.PAIRS[pair]
    entry = close + d * 0.5 * meta.spread_pips * meta.pip
    risk = abs(entry - sl)
    if (sl - entry) * d >= 0 or risk / meta.pip < C.H1_MIN_STOP_PIPS or risk > 3 * atr_h1:
        return None
    rr = resolve_v3(pair, d, entry, sl, barrier, rr_lo, rr_hi)
    if rr is None:
        return None
    be = rr["rr"] >= C.H1_BE_MIN_TARGET
    if barrier is None:
        label = f"{barrier_label} → capped at 1:{rr['rr']:.2f}"
    else:
        label = (f"{barrier_label} {barrier:.{_prec(meta)}f} · {rr['r_avail']:.2f}R runway, "
                 f"target 92% → 1:{rr['rr']:.2f}")
    return Setup(pair=pair, strategy=strategy, direction=d, session=session, signal_time=t_sig,
                 entry_type="MARKET", entry=float(entry), sl=float(sl), tp=float(rr["tp"]), rr=float(rr["rr"]),
                 tier=f"1:{rr['rr']:.2f}", barrier_price=None if barrier is None else float(barrier),
                 barrier_label=label, breakeven_at_1r=be, fill_deadline=t_sig, expiry=expiry, tags=list(tags),
                 context={**(context or {}), "r_avail": None if math.isinf(rr["r_avail"]) else round(rr["r_avail"], 3)},
                 bar_minutes=15, be_offset_pips=C.H1_BE_OFFSET_PIPS if be else 0.0)


def daily_frame(m15: pd.DataFrame) -> pd.DataFrame:
    """Completed UTC-day D1 bars (weekend stubs dropped) with the trend features T needs."""
    d = m15.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    d = d[d.index.dayofweek < 5]
    out = pd.DataFrame(index=d.index)
    out["d_close"] = d["close"]
    out["d_ema20"], out["d_ema50"] = I.ema(d["close"], 20), I.ema(d["close"], 50)
    out["d_ret60"] = d["close"] / d["close"].shift(60) - 1
    datr = I.atr(d, 14)
    out["d_atr_pct"] = datr.rolling(250, min_periods=250).apply(lambda w: (w[:-1] < w[-1]).mean(), raw=True)
    return out


# --------------------------------------------------------------------------- family T
def family_t(pair, f, ctx, p, start_i, allow_tokyo):
    """Daily trend continuation, H1 pullback-and-resume entry."""
    strat = p["id"]
    dly = I.align_htf(daily_frame(ctx.m15[pair]), f.index, 24 * 60, 60)
    up = (dly["d_close"] > dly["d_ema50"]) & (dly["d_ema20"] > dly["d_ema50"])
    dn = (dly["d_close"] < dly["d_ema50"]) & (dly["d_ema20"] < dly["d_ema50"])
    if p.get("tsmom"):
        up = (dly["d_ret60"] > 0) & (dly["d_close"] > dly["d_ema50"])
        dn = (dly["d_ret60"] < 0) & (dly["d_close"] < dly["d_ema50"])
    if p.get("vol_band"):
        lo, hi = p["vol_band"]
        ok = dly["d_atr_pct"].between(lo, hi)
        up, dn = up & ok, dn & ok
    o, h, l, c = (f[k].to_numpy() for k in ("open", "high", "low", "close"))
    e20, atr = f["ema20"].to_numpy(), f["atr"].to_numpy()
    lo4 = f["low"].rolling(4).min().to_numpy()
    hi4 = f["high"].rolling(4).max().to_numpy()
    hour_close = (f.index + pd.Timedelta(hours=1)).hour.to_numpy()
    active = (hour_close >= C.H1_ACTIVE_CLOSE_HOURS[0]) & (hour_close <= C.H1_ACTIVE_CLOSE_HOURS[1])
    h_prev = np.roll(h, 1)
    l_prev = np.roll(l, 1)
    longs = active & up.to_numpy() & (lo4 <= e20) & (c > o) & (c > h_prev) & (c > e20)
    shorts = active & dn.to_numpy() & (hi4 >= e20) & (c < o) & (c < l_prev) & (c < e20)
    out = []
    for d, sig in ((1, longs), (-1, shorts)):
        for i in np.flatnonzero(sig):
            if i < max(start_i, 5) or not np.isfinite(atr[i]):
                continue
            row = f.iloc[i]
            sl = lo4[i] - 0.3 * atr[i] if d > 0 else hi4[i] + 0.3 * atr[i]
            entry_raw = c[i]
            barrier, lab = _nearest(collect_barriers(pair, ctx, f, i, d, entry_raw), entry_raw)
            s = make_setup(pair, strat, d, row["t_close"], entry_raw, sl, barrier, lab, p["rr"][0], p["rr"][1],
                           row["t_close"] + pd.Timedelta(hours=C.H1_MAX_HOLD_HOURS), atr[i],
                           ["Daily trend " + ("up" if d > 0 else "down"), "H1 EMA20 pullback", "Resumption close"],
                           context={"h1_adx": round(float(row["h1_adx"]), 1), "rsi": round(float(row["rsi"]), 1)})
            if s:
                out.append(s)
    return out


# --------------------------------------------------------------------------- family F
def fix_time_utc(day: pd.Timestamp) -> pd.Timestamp:
    local = pd.Timestamp(year=day.year, month=day.month, day=day.day, hour=16, tz=LONDON)
    return local.tz_convert("UTC")


def last_weekday_of_month(day: pd.Timestamp) -> bool:
    nxt = day + pd.Timedelta(days=1)
    while nxt.dayofweek >= 5:
        nxt += pd.Timedelta(days=1)
    return nxt.month != day.month


def family_f(pair, f, ctx, p, start_i, allow_tokyo):
    """Fade the pre-fix move at 16:00 London; target = the pre-fix starting price."""
    strat = p["id"]
    m15 = ctx.m15[pair]
    h1 = ctx.h1[pair]
    h1_atr = I.atr(h1, 14)
    start_t = f.index[min(start_i, len(f) - 1)]
    days = pd.DatetimeIndex(sorted(set(m15.index.normalize())))
    days = days[(days >= start_t.normalize()) & (days.dayofweek < 5)]
    out = []
    for day in days:
        if p.get("month_end") and not last_weekday_of_month(day):
            continue
        tf = fix_time_utc(day)
        w = m15.loc[tf - pd.Timedelta(minutes=60): tf - pd.Timedelta(minutes=1)]
        if len(w) != 4 or w.index[0] != tf - pd.Timedelta(minutes=60):
            continue
        atr = h1_atr.get(tf - pd.Timedelta(hours=1), np.nan)
        if not np.isfinite(atr):
            continue
        start, close = w["open"].iloc[0], w["close"].iloc[-1]
        m = close - start
        if m >= p["k"] * atr:
            d, sl = -1, w["high"].max() + 0.3 * atr
        elif m <= -p["k"] * atr:
            d, sl = 1, w["low"].min() - 0.3 * atr
        else:
            continue
        s = make_setup(pair, strat, d, tf, close, sl, start, "Pre-fix price (15:00 London open)", 1.0, 2.0,
                       tf.normalize() + pd.Timedelta(hours=21), atr,
                       ["4pm London fix", f"Pre-fix move {m / atr:+.2f} ATR", "Fade"], session="FIX",
                       context={"prefix_move_atr": round(float(m / atr), 2)})
        if s:
            out.append(s)
    return out


# --------------------------------------------------------------------------- family SE
def seasonal_direction(pair: str, window: str) -> int:
    """+1 buy the pair, -1 sell, 0 skip (see PREREGISTRATION.md, family S)."""
    meta = C.PAIRS[pair]
    rb, rq = REGION[meta.base], REGION[meta.quote]
    if rb == rq:
        return 0
    if window == "EU":                 # sell the European currency
        return -1 if rb == "EU" else (1 if rq == "EU" else 0)
    if window == "AM":                 # buy the non-American currency
        return -1 if rb == "AM" else (1 if rq == "AM" else 0)
    return 0


def family_se(pair, f, ctx, p, start_i, allow_tokyo):
    strat = p["id"]
    d = seasonal_direction(pair, p["window"])
    if d == 0:
        return []
    close_hour, exit_hour = p["close_hour"], p["exit_hour"]
    c, atr = f["close"].to_numpy(), f["atr"].to_numpy()
    out = []
    for i in np.flatnonzero(((f.index + pd.Timedelta(hours=1)).hour == close_hour)
                            & (f.index.dayofweek < 5)):
        if i < start_i or not np.isfinite(atr[i]):
            continue
        row = f.iloc[i]
        entry_raw = c[i]
        sl = entry_raw + d * 0.5 * C.PAIRS[pair].spread_pips * C.PAIRS[pair].pip - d * atr[i]
        barrier, lab = _nearest(collect_barriers(pair, ctx, f, i, d, entry_raw), entry_raw)
        s = make_setup(pair, strat, d, row["t_close"], entry_raw, sl, barrier, lab, 1.0, 2.0,
                       row["t_close"].normalize() + pd.Timedelta(hours=exit_hour), atr[i],
                       [p["label"], "Time-of-day flow"], session=p["window"])
        if s:
            out.append(s)
    return out


V3 = {
    "T1": (family_t, dict(rr=(1.0, 2.0))),
    "T2": (family_t, dict(rr=(1.3, 2.0))),
    "T3": (family_t, dict(rr=(1.0, 2.0), vol_band=(0.20, 0.80))),
    "T4": (family_t, dict(rr=(1.0, 2.0), tsmom=True)),
    "F1": (family_f, dict(k=0.5)),
    "F2": (family_f, dict(k=0.3, month_end=True)),
    "F3": (family_f, dict(k=1.0)),
    "SE1": (family_se, dict(window="EU", close_hour=8, exit_hour=12, label="Europe-only hours: sell EUR/GBP/CHF")),
    "SE2": (family_se, dict(window="AM", close_hour=17, exit_hour=21, label="Americas-only hours: buy vs USD/CAD")),
}


# --------------------------------------------------------------------------- family CRT (round 4)
CRT_TF = {"H1": ("1h", 6), "H4": ("4h", 12), "D1": ("1D", 48)}


def family_crt(pair, f, ctx, p, start_i, allow_tokyo):
    """Candle Range Theory: C2 sweeps C1's range and closes back inside -> trade to C1's other side."""
    strat = p["id"]
    rule, hold_h = CRT_TF[p["tf"]]
    m15 = ctx.m15[pair]
    step = pd.Timedelta(rule if rule != "1D" else "24h")
    c = m15.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    c = c[c.index.dayofweek < 5]
    atr_tf = I.atr(c, 14)
    h1 = ctx.h1[pair]
    h1_idx = h1.index
    ff = f
    start_t = f.index[min(start_i, len(f) - 1)]
    out = []
    hi, lo, cl = c["high"].to_numpy(), c["low"].to_numpy(), c["close"].to_numpy()
    times = c.index
    for k in range(15, len(c)):
        t2 = times[k]
        if times[k - 1] != t2 - step or t2 < start_t:
            continue
        t_sig = t2 + step
        if t_sig.hour > 20 or t_sig.dayofweek > 4 and p["tf"] != "D1":
            continue
        a = atr_tf.iloc[k]
        if not np.isfinite(a):
            continue
        h1_, l1_, h2, l2, c2 = hi[k - 1], lo[k - 1], hi[k], lo[k], cl[k]
        up_sweep = h2 > h1_ and c2 < h1_ and c2 > l1_
        dn_sweep = l2 < l1_ and c2 > l1_ and c2 < h1_
        if up_sweep == dn_sweep:
            continue
        d = -1 if up_sweep else 1
        if p.get("deep"):
            depth = (h2 - h1_) if up_sweep else (l1_ - l2)
            mid = (h1_ + l1_) / 2
            if depth < 0.15 * a or (up_sweep and c2 > mid) or (dn_sweep and c2 < mid):
                continue
        sl = (h2 + 0.1 * a) if up_sweep else (l2 - 0.1 * a)
        extreme = l1_ if up_sweep else h1_
        entry_raw, t_entry = c2, t_sig
        if p.get("ltf"):
            w = m15.loc[t_sig: t_sig + pd.Timedelta(minutes=105)]
            prev = m15.loc[t_sig - pd.Timedelta(minutes=60): t_sig - pd.Timedelta(minutes=1)]
            allb = pd.concat([prev.tail(4), w])
            found = None
            for j in range(4, len(allb)):
                if allb.index[j] < t_sig:
                    continue
                ref = allb.iloc[j - 4:j]
                if (d < 0 and allb["close"].iloc[j] < ref["low"].min()) or (d > 0 and allb["close"].iloc[j] > ref["high"].max()):
                    found = j
                    break
            if found is None:
                continue
            entry_raw = float(allb["close"].iloc[found])
            t_entry = allb.index[found] + pd.Timedelta(minutes=15)
        # nearest of C1's opposite extreme and the structural barrier set
        j = h1_idx.searchsorted(t_entry - pd.Timedelta(hours=1), side="right") - 1
        cand = [(extreme, f"CRT C1 {'low' if d < 0 else 'high'}")]
        if j >= 5:
            cand += collect_barriers(pair, ctx, ff, j, d, entry_raw)
        cand = [x for x in cand if (x[0] - entry_raw) * d > 0]
        barrier, lab = min(cand, key=lambda x: abs(x[0] - entry_raw)) if cand else (None, "No opposing structure")
        s = make_setup(pair, strat, d, t_entry, entry_raw, sl, barrier, lab, 1.0, 2.0,
                       t_entry + pd.Timedelta(hours=hold_h), 0.5 * a,
                       [f"CRT {p['tf']}", "C2 swept C1 range", "Closed back inside"], session=f"CRT{p['tf']}")
        if s:
            out.append(s)
    return out


V3.update({
    "CRT1": (family_crt, dict(tf="H4")),
    "CRT2": (family_crt, dict(tf="D1")),
    "CRT3": (family_crt, dict(tf="H1")),
    "CRT4": (family_crt, dict(tf="H4", deep=True)),
    "CRT5": (family_crt, dict(tf="H4", ltf=True)),
})


def generate_v3(pair: str, strategy: str, ctx, start_i: int = 0) -> list[Setup]:
    fn, params = V3[strategy]
    f = ctx.features(pair, "H1")
    return fn(pair, f, ctx, {**params, "id": strategy}, start_i, True)
