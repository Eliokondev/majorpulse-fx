"""Three regime-gated strategies + the Structure-Driven Dynamic R:R Resolver.

The same `generate_setups` function feeds both the walk-forward backtester and
the live scanner, so what is validated is exactly what is published.

R:R is NEVER manufactured: the resolver measures the distance to the nearest
opposing liquidity barrier and only assigns a tier that fits inside it.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from . import config as C
from . import indicators as I
from . import macro_filter as M


# =========================================================================== data model
@dataclass
class Setup:
    pair: str
    strategy: str
    direction: int                 # +1 BUY, -1 SELL
    session: str
    signal_time: pd.Timestamp      # close time of the trigger candle
    entry_type: str                # "MARKET" | "LIMIT"
    entry: float
    sl: float
    tp: float
    rr: float
    tier: str                      # "1:1.2" ... "1:2.0"
    barrier_price: float | None
    barrier_label: str
    breakeven_at_1r: bool
    fill_deadline: pd.Timestamp
    expiry: pd.Timestamp
    tags: list = field(default_factory=list)
    context: dict = field(default_factory=dict)
    bar_minutes: int = 15          # bar size used to walk the trade after entry
    be_offset_pips: float = 0.0    # breakeven stop offset (spec v2: +0.5 pip)

    @property
    def id(self) -> str:
        raw = f"{self.pair}|{self.strategy}|{self.direction}|{self.signal_time.isoformat()}"
        return hashlib.sha1(raw.encode()).hexdigest()[:12]

    @property
    def risk(self) -> float:
        return abs(self.entry - self.sl)

    def to_json(self) -> dict:
        meta = C.PAIRS[self.pair]
        d = asdict(self)
        for k in ("signal_time", "fill_deadline", "expiry"):
            d[k] = getattr(self, k).isoformat()
        prec = 3 if meta.pip == 0.01 else 5
        for k in ("entry", "sl", "tp"):
            d[k] = round(d[k], prec)
        if d["barrier_price"] is not None:
            d["barrier_price"] = round(d["barrier_price"], prec)
        d.update(id=self.id, symbol=meta.symbol, category=meta.category,
                 side="BUY" if self.direction > 0 else "SELL",
                 strategy_name=C.STRATEGY_NAMES[self.strategy],
                 sl_pips=round(self.risk / meta.pip, 1),
                 tp_pips=round(abs(self.tp - self.entry) / meta.pip, 1))
        return d


# =========================================================================== context
@dataclass
class MarketContext:
    m15: dict[str, pd.DataFrame]
    h1: dict[str, pd.DataFrame]
    h4: dict[str, pd.DataFrame]
    dxy_h1: pd.DataFrame
    strength: pd.DataFrame
    strength_rank: pd.DataFrame | None = None

    @classmethod
    def from_m15(cls, m15: dict[str, pd.DataFrame], dxy_h1: pd.DataFrame | None = None) -> "MarketContext":
        from .data_fetcher import resample, synthetic_dxy
        h1 = {p: resample(df, "1h") for p, df in m15.items()}
        h4 = {p: resample(df, "4h") for p, df in m15.items()}
        if dxy_h1 is None:
            dxy_h1 = resample(synthetic_dxy(m15), "1h")
        return cls(m15=m15, h1=h1, h4=h4, dxy_h1=dxy_h1, strength=M.currency_strength(h1),
                   strength_rank=M.currency_strength_rank(h1))

    def bars(self, pair: str, tf: str = "M15") -> pd.DataFrame:
        if tf == "M15":
            return self.m15[pair]
        if tf == "H1":
            return self.h1[pair]
        from .data_fetcher import resample
        cache = self.__dict__.setdefault("_bars_cache", {})
        key = (pair, tf, len(self.m15[pair]))
        if key not in cache:
            cache[key] = resample(self.m15[pair], f"{C.TIMEFRAME_MINUTES[tf]}min")
        return cache[key]

    def features(self, pair: str, tf: str = "M15") -> pd.DataFrame:
        cache = self.__dict__.setdefault("_feat_cache", {})
        key = (pair, tf, len(self.m15[pair]))
        if key not in cache:
            cache[key] = build_features(pair, self, tf=tf)
        return cache[key]


def session_of(ts: pd.Timestamp) -> str | None:
    m = ts.hour * 60 + ts.minute
    for name, (a, b) in C.SESSIONS.items():
        if a <= m < b:
            return name
    return None


def _expiry(ts: pd.Timestamp, session: str) -> pd.Timestamp:
    return ts.normalize() + pd.Timedelta(minutes=C.SESSION_EXPIRY[session])


# =========================================================================== features
def build_features(pair: str, ctx: MarketContext, bb_dev: float = 2.2, tf: str = "M15") -> pd.DataFrame:
    """Entry-timeframe features (M15 or M30) with H1/H4 context joined look-ahead-free."""
    tf_min = C.TIMEFRAME_MINUTES[tf]
    if tf == "H1":
        bb_dev = C.H1_PARAMS["S3_REVERSION"]["bb_dev"]
    df = ctx.bars(pair, tf).copy()
    h1 = ctx.h1[pair]
    c = df["close"]
    df["ema20"], df["ema50"] = I.ema(c, 20), I.ema(c, 50)
    df["rsi"] = I.rsi(c, 14)
    df["rsi2"] = I.rsi(c, 2)
    df["atr"] = I.atr(df, 14)
    bb = I.bollinger(c, 20, bb_dev)
    df["bb_mid"], df["bb_up"], df["bb_lo"] = bb["mid"], bb["upper"], bb["lower"]
    df = df.join(I.candle_patterns(df)).join(I.asian_range(df, *C.ASIAN_RANGE)).join(I.previous_day_levels(df))
    div = I.rsi_divergence(df, df["rsi"], 20)
    df["div_bear"] = div["bear"].rolling(3, min_periods=1).max().astype(bool)
    df["div_bull"] = div["bull"].rolling(3, min_periods=1).max().astype(bool)

    h1f = pd.DataFrame(index=h1.index)
    h1f["h1_adx"] = I.adx(h1, 14)
    h1f["h1_adx_rising"] = h1f["h1_adx"] > h1f["h1_adx"].shift(3)
    h1f["h1_close"] = h1["close"]
    h1f["h1_ema50"], h1f["h1_ema200"] = I.ema(h1["close"], 50), I.ema(h1["close"], 200)
    h1f["h1_ema50_slope"] = h1f["h1_ema50"] - h1f["h1_ema50"].shift(5)
    h1bb = I.bollinger(h1["close"], 20, 2.0)
    h1f["h1_bb_flat"] = (h1bb["width"] / h1bb["width"].shift(10) - 1).abs() < 0.20
    h1f["h1_atr"] = I.atr(h1, 14)
    h1f["h1_hi72"] = h1["high"].shift(1).rolling(72).max()
    h1f["h1_lo72"] = h1["low"].shift(1).rolling(72).min()
    df = df.join(I.align_htf(h1f, df.index, 60, tf_min))
    for col in ("h1_adx_rising", "h1_bb_flat"):
        df[col] = df[col].fillna(False).astype(bool)

    mac = M.macro_frame(pair, df.index, ctx.strength, ctx.dxy_h1, ctx.h4, tf_min)
    df = df.join(mac)
    df["session"] = [session_of(t) or "" for t in df.index]
    df["t_close"] = df.index + pd.Timedelta(minutes=tf_min)
    if tf == "H1" and ctx.strength_rank is not None:
        meta = C.PAIRS[pair]
        sr = ctx.strength_rank
        df["sr_diff"] = I.align_htf((sr[meta.base] - sr[meta.quote]).rename("x"), df.index, 60, 60)["x"]
    df.attrs["tf"], df.attrs["tf_min"] = tf, tf_min
    return df


# =========================================================================== R:R resolver
def collect_barriers(pair: str, ctx: MarketContext, feats: pd.DataFrame, i: int,
                     direction: int, entry: float) -> list[tuple[float, str]]:
    """Opposing liquidity in the trade's path: Asian range, PDH/PDL, unmitigated
    H1/H4 swings. Returned as (price, label) strictly beyond entry."""
    row = feats.iloc[i]
    now = row["t_close"]
    lv: list[tuple[float, str]] = []
    if direction > 0:
        for col, lab in (("asian_high", "Asian High"), ("pdh", "PDH")):
            if not math.isnan(row[col]):
                lv.append((row[col], lab))
        kind = "high"
    else:
        for col, lab in (("asian_low", "Asian Low"), ("pdl", "PDL")):
            if not math.isnan(row[col]):
                lv.append((row[col], lab))
        kind = "low"
    for tf, lookback in (("H1", pd.Timedelta(days=10)), ("H4", pd.Timedelta(days=30))):
        frame = ctx.h1[pair] if tf == "H1" else ctx.h4[pair]
        sw = _swings_cache(pair, tf, frame)
        for p in I.unmitigated_levels(frame, sw, now, kind, lookback, ltf=ctx.m15[pair]):
            lv.append((p, f"{tf} Swing {'High' if kind == 'high' else 'Low'}"))
    return [(p, lab) for p, lab in lv if (p - entry) * direction > 0]


_SWING_CACHE: dict = {}


def _swings_cache(pair: str, tf: str, frame: pd.DataFrame) -> pd.DataFrame:
    key = (pair, tf, len(frame), frame.index[-1] if len(frame) else None)
    if key not in _SWING_CACHE:
        _SWING_CACHE[key] = I.swing_points(frame, C.SWING_ORDER[tf])
    return _SWING_CACHE[key]


def resolve_rr(pair: str, strategy: str, direction: int, entry: float, sl: float,
               barriers: list[tuple[float, str]], trend_unlock: bool,
               fixed_target: tuple[float, str] | None = None, max_tier: float | None = None) -> dict | None:
    """Return {tp, rr, tier, barrier_price, barrier_label, breakeven, r_avail} or None (REJECT).

    `max_tier` lets a strategy deliberately bank profit BELOW the structural runway
    (e.g. 1:1.0 when 1.6R is available). The target is never placed beyond structure."""
    meta = C.PAIRS[pair]
    risk = abs(entry - sl)
    if risk <= 0:
        return None
    buf = C.TP_BARRIER_BUFFER_PIPS * meta.pip
    tiers = [t for t in C.RR_TIERS[strategy] if max_tier is None or t <= max_tier + 1e-9]
    if not tiers:
        return None

    if fixed_target is not None:          # Strategy C: target is the 20 SMA equilibrium
        b_price, b_label = fixed_target
        r_avail = (abs(b_price - entry) - buf) / risk
        if (b_price - entry) * direction <= 0 or r_avail < C.RR_REJECT_BELOW:
            return None
        rr = min(r_avail, max(tiers))
        tier = max(t for t in tiers if t <= rr + 1e-9)
        tp = entry + direction * rr * risk
        return dict(tp=tp, rr=round(rr, 2), tier=f"1:{tier:.1f}", barrier_price=b_price,
                    barrier_label=b_label, breakeven=False, r_avail=r_avail, trend_unlock=False,
                    reason=f"Mean-reversion target at {b_label} {b_price:.{_prec(meta)}f}")

    if barriers:
        b_price, b_label = min(barriers, key=lambda x: abs(x[0] - entry))
        r_avail = (abs(b_price - entry) - buf) / risk
        reason_base = f"{b_label} {b_price:.{_prec(meta)}f}"
    else:
        b_price, b_label, r_avail = None, "No opposing structure in lookback", math.inf
        reason_base = b_label

    if r_avail < max(C.RR_REJECT_BELOW, min(tiers)):
        return None
    allowed = [t for t in tiers if t <= r_avail + 1e-9 and (t < 2.0 or trend_unlock)]
    if not allowed:
        return None
    tier = max(allowed)
    tp = entry + direction * tier * risk
    runway = "Unobstructed runway" if tier == 2.0 else "Runway capped"
    return dict(tp=tp, rr=tier, tier=f"1:{tier:.1f}", barrier_price=b_price, barrier_label=b_label,
                breakeven=tier >= 2.0, r_avail=r_avail, trend_unlock=trend_unlock, reason=f"{runway} to {reason_base} ({r_avail:.2f}R available)"
                if b_price is not None else f"{runway}: {reason_base}")


def _prec(meta) -> int:
    return 3 if meta.pip == 0.01 else 5


# =========================================================================== strategies
def _session_ok(pair: str, strategy: str, session: str | None, allow_tokyo: bool) -> bool:
    if not session or session not in C.SESSIONS:
        return False
    if session == "TOKYO":
        return allow_tokyo and C.PAIRS[pair].tokyo_candidate and strategy != "A"
    return True


def _strength_ok(row_or_frame, direction: int, mode: str, kind: str = "trend"):
    """mode: 'spec' (Top-3/Bottom-3 + spread>=40, or |spread|>75 for MR),
    'soft' (spread >= 15 aligned, or |spread|>45 for MR), 'off'."""
    if mode == "off":
        return True if not isinstance(row_or_frame, pd.DataFrame) else pd.Series(True, index=row_or_frame.index)
    side = "long" if direction > 0 else "short"
    if kind == "trend":
        col = f"trend_{side}_ok" if mode == "spec" else f"soft_{side}_ok"
    else:
        col = f"mr_{side}_ok" if mode == "spec" else f"mr_soft_{side}_ok"
    return row_or_frame[col]


def strategy_a(pair, feats, ctx, p, start_i, allow_tokyo) -> list[Setup]:
    meta = C.PAIRS[pair]
    out: list[Setup] = []
    h, l, o, c = (feats[k].to_numpy() for k in ("high", "low", "open", "close"))
    atr = feats["atr"].to_numpy()
    ah, al = feats["asian_high"].to_numpy(), feats["asian_low"].to_numpy()
    sessions = feats["session"].to_numpy()
    idx = feats.index
    used = set()
    n = len(feats)
    for i in range(max(start_i, 20), n):
        sess = sessions[i]
        if sess not in ("LONDON", "NY") or math.isnan(ah[i]):
            continue
        for direction in (-1, +1):
            key = (idx[i].date(), sess, direction)
            if key in used:
                continue
            swept = (h[i] > ah[i] and c[i] < ah[i]) if direction < 0 else (l[i] < al[i] and c[i] > al[i])
            if not swept:
                continue
            lb = int(p["mss_lookback"])
            ref = l[i - lb:i].min() if direction < 0 else h[i - lb:i].max()
            for j in range(i + 1, min(i + 1 + int(p["mss_window"]), n)):
                body = abs(c[j] - o[j])
                mss = (c[j] < ref) if direction < 0 else (c[j] > ref)
                if not (mss and body >= p["displacement_atr"] * atr[j]):
                    continue
                fvg = None
                for k in (j, j + 1):
                    if k >= n or k < 2:
                        continue
                    if direction < 0 and h[k] < l[k - 2]:
                        fvg = (l[k - 2], h[k], k)
                    if direction > 0 and l[k] > h[k - 2]:
                        fvg = (l[k], h[k - 2], k)
                    if fvg:
                        break
                if not fvg:
                    break
                top, bot, k = fvg
                row = feats.iloc[k]
                ok = bool(_strength_ok(row, direction, p["strength_mode"])) and \
                     bool(row["route_short_ok" if direction < 0 else "route_long_ok"])
                if not ok:
                    break
                entry = (top + bot) / 2
                extreme = h[i:k + 1].max() if direction < 0 else l[i:k + 1].min()
                sl = extreme - direction * meta.sl_buffer_a * meta.pip
                bars = collect_barriers(pair, ctx, feats, k, direction, entry)
                htf_aligned = (row["h1_close"] > row["h1_ema50"] > row["h1_ema200"]) if direction > 0 else \
                              (row["h1_close"] < row["h1_ema50"] < row["h1_ema200"])
                trend_unlock = bool(row["h1_adx"] > C.ADX_TREND_UNLOCK) or bool(htf_aligned)
                rr = resolve_rr(pair, "A", direction, entry, sl, bars, trend_unlock, max_tier=p.get("max_tier"))
                if rr is None:
                    break
                t_sig = row["t_close"]
                out.append(_mk(pair, "A", direction, sess, t_sig, "LIMIT", entry, sl, rr,
                               t_sig + pd.Timedelta(minutes=feats.attrs.get("tf_min", 15) * int(p["fill_window"])), row,
                               [f"Swept Asian {'High' if direction < 0 else 'Low'}", "MSS + FVG"]))
                used.add(key)
                break
    return out


def strategy_b(pair, feats, ctx, p, start_i, allow_tokyo) -> list[Setup]:
    out: list[Setup] = []
    f = feats
    trend_bull = (f["h1_adx"] > p["adx_min"]) & f["h1_adx_rising"] & (f["h1_close"] > f["h1_ema50"]) & \
                 (f["h1_ema50"] > f["h1_ema200"]) & (f["h1_ema50_slope"] > 0)
    trend_bear = (f["h1_adx"] > p["adx_min"]) & f["h1_adx_rising"] & (f["h1_close"] < f["h1_ema50"]) & \
                 (f["h1_ema50"] < f["h1_ema200"]) & (f["h1_ema50_slope"] < 0)
    lo3, hi3 = f["low"].rolling(3).min(), f["high"].rolling(3).max()
    zone_bull = (lo3 <= f["ema20"]) & (lo3 >= f["ema50"] - 0.25 * f["atr"]) & (f["ema20"] > f["ema50"])
    zone_bear = (hi3 >= f["ema20"]) & (hi3 <= f["ema50"] + 0.25 * f["atr"]) & (f["ema20"] < f["ema50"])
    r1 = f["rsi"].shift(1)
    rsi_bull = r1.between(p["rsi_lo"], p["rsi_hi"])
    rsi_bear = r1.between(100 - p["rsi_hi"], 100 - p["rsi_lo"])
    pat = I.candle_patterns(f, p["pin_ratio"])
    if p["trigger"] == "spec":
        trig_bull = (pat["bull_engulf"] | pat["bull_pin"]) & (f["close"] > f["ema20"])
        trig_bear = (pat["bear_engulf"] | pat["bear_pin"]) & (f["close"] < f["ema20"])
    else:  # "close": any decisive candle reclaiming the 20 EMA (body >= 50% of range)
        rng_ = (f["high"] - f["low"]).replace(0, np.nan)
        trig_bull = (f["close"] > f["open"]) & ((f["close"] - f["open"]) / rng_ >= 0.5) & (f["close"] > f["ema20"])
        trig_bear = (f["close"] < f["open"]) & ((f["open"] - f["close"]) / rng_ >= 0.5) & (f["close"] < f["ema20"])
    if p["rsi_window"] > 1:
        rmin, rmax = f["rsi"].shift(1).rolling(p["rsi_window"]).min(), f["rsi"].shift(1).rolling(p["rsi_window"]).max()
        rsi_bull = rmin.between(p["rsi_lo"], p["rsi_hi"])
        rsi_bear = rmax.between(100 - p["rsi_hi"], 100 - p["rsi_lo"])
    long_sig = trend_bull & zone_bull & rsi_bull & trig_bull & _strength_ok(f, 1, p["strength_mode"]) & f["route_long_ok"]
    short_sig = trend_bear & zone_bear & rsi_bear & trig_bear & _strength_ok(f, -1, p["strength_mode"]) & f["route_short_ok"]
    used = set()
    for direction, sig in ((+1, long_sig), (-1, short_sig)):
        for i in np.flatnonzero(sig.to_numpy()):
            if i < start_i:
                continue
            row = f.iloc[i]
            sess = row["session"]
            if not _session_ok(pair, "B", sess, allow_tokyo):
                continue
            key = (f.index[i].date(), sess)
            if key in used:
                continue
            entry = row["close"]
            swing = f["low"].iloc[max(0, i - 5):i + 1].min() if direction > 0 else f["high"].iloc[max(0, i - 5):i + 1].max()
            dist = max(p["sl_atr"] * row["atr"], abs(entry - swing) + 0.2 * row["atr"])
            sl = entry - direction * dist
            bars = collect_barriers(pair, ctx, f, i, direction, entry)
            rr = resolve_rr(pair, "B", direction, entry, sl, bars, trend_unlock=True, max_tier=p.get("max_tier"))
            if rr is None:
                continue
            out.append(_mk(pair, "B", direction, sess, row["t_close"], "MARKET", entry, sl, rr,
                           row["t_close"], row, [f"H1 ADX {row['h1_adx']:.0f}", "EMA20/50 pullback"]))
            used.add(key)
    return out


def strategy_c(pair, feats, ctx, p, start_i, allow_tokyo) -> list[Setup]:
    out: list[Setup] = []
    f = feats
    if abs(p["bb_dev"] - 2.2) > 1e-9:
        bb = I.bollinger(f["close"], 20, p["bb_dev"])
        up, lo = bb["upper"], bb["lower"]
    else:
        up, lo = f["bb_up"], f["bb_lo"]
    regime = (f["h1_adx"] < p["adx_max"]) & f["h1_bb_flat"]
    ph, pl, pr = f["high"].shift(1), f["low"].shift(1), f["rsi"].shift(1)
    pierce_up = (ph > up.shift(1)) & (pr > p["rsi_ob"])
    pierce_dn = (pl < lo.shift(1)) & (pr < p["rsi_os"])
    if p["require_divergence"]:
        pierce_up &= f["div_bear"].shift(1, fill_value=False)
        pierce_dn &= f["div_bull"].shift(1, fill_value=False)
    if p["require_sr"]:
        pierce_up &= ph >= f["h1_hi72"] - 0.3 * f["h1_atr"]
        pierce_dn &= pl <= f["h1_lo72"] + 0.3 * f["h1_atr"]
    back_in_short = f["close"] < up
    back_in_long = f["close"] > lo
    short_sig = regime & pierce_up & back_in_short & f["route_short_ok"]
    long_sig = regime & pierce_dn & back_in_long & f["route_long_ok"]
    short_sig &= _strength_ok(f, -1, p["strength_mode"], "mr")
    long_sig &= _strength_ok(f, 1, p["strength_mode"], "mr")
    used = set()
    for direction, sig in ((+1, long_sig), (-1, short_sig)):
        for i in np.flatnonzero(sig.fillna(False).to_numpy()):
            if i < start_i or i < 1:
                continue
            row = f.iloc[i]
            sess = row["session"]
            if not _session_ok(pair, "C", sess, allow_tokyo):
                continue
            key = (f.index[i].date(), sess)
            if key in used:
                continue
            entry = row["close"]
            extreme = max(f["high"].iloc[i - 1], f["high"].iloc[i]) if direction < 0 else min(f["low"].iloc[i - 1], f["low"].iloc[i])
            sl = extreme - direction * p["sl_atr"] * row["atr"]
            rr = resolve_rr(pair, "C", direction, entry, sl, [], False,
                            fixed_target=(row["bb_mid"], "Middle BB (20 SMA)"), max_tier=p.get("max_tier"))
            if rr is None:
                continue
            out.append(_mk(pair, "C", direction, sess, row["t_close"], "MARKET", entry, sl, rr,
                           row["t_close"], row, [f"H1 ADX {row['h1_adx']:.0f} (range)", "BB re-entry"]))
            used.add(key)
    return out


def _mk(pair, strat, direction, sess, t_sig, etype, entry, sl, rr, fill_deadline, row, tags) -> Setup:
    meta = C.PAIRS[pair]
    ctx_tags = list(tags)
    ctx_tags.append("DXY aligned" if meta.is_usd else "H4 legs aligned")
    ctx_tags.append(f"Strength spread {row['strength_spread']:+.0f}")
    return Setup(pair=pair, strategy=strat, direction=direction, session=sess, signal_time=t_sig,
                 entry_type=etype, entry=float(entry), sl=float(sl), tp=float(rr["tp"]), rr=float(rr["rr"]),
                 tier=rr["tier"], barrier_price=None if rr["barrier_price"] is None else float(rr["barrier_price"]),
                 barrier_label=rr["reason"], breakeven_at_1r=bool(rr["breakeven"]),
                 fill_deadline=fill_deadline, expiry=_expiry(row.name if isinstance(row.name, pd.Timestamp) else t_sig - pd.Timedelta(minutes=15), sess),
                 tags=ctx_tags, context={"h1_adx": round(float(row["h1_adx"]), 1),
                                         "strength_spread": round(float(row["strength_spread"]), 1),
                                         "rsi": round(float(row["rsi"]), 1),
                                         "r_avail": None if rr.get("r_avail") in (None, math.inf) else round(float(rr["r_avail"]), 3),
                                         "trend_unlock": bool(rr.get("trend_unlock", False))})


def strategy_d(pair, feats, ctx, p, start_i, allow_tokyo) -> list[Setup]:
    """H1 Trend Pullback (research-derived): H1 trend (close/EMA50/EMA200, ADX), optional
    H4 agreement, M15 pullback that tags the 20 EMA without closing through the 50,
    entry on a decisive M15 candle back in trend. Stop beyond the pullback swing."""
    f = feats
    out, used = [], set()
    h4s = I.align_htf(I.htf_trend_state(ctx.h4[pair]).rename("s"), f.index, 240, f.attrs.get("tf_min", 15))["s"].fillna(0).to_numpy()
    up = (f["h1_close"] > f["h1_ema50"]) & (f["h1_ema50"] > f["h1_ema200"]) & (f["h1_adx"] > p["adx_min"])
    dn = (f["h1_close"] < f["h1_ema50"]) & (f["h1_ema50"] < f["h1_ema200"]) & (f["h1_adx"] > p["adx_min"])
    look = int(p["look"])
    rng = (f["high"] - f["low"]).replace(0, np.nan)
    bull = (f["close"] > f["open"]) & ((f["close"] - f["open"]) / rng >= p["body"]) & (f["close"] > f["ema20"])
    bear = (f["close"] < f["open"]) & ((f["open"] - f["close"]) / rng >= p["body"]) & (f["close"] < f["ema20"])
    lo_n, hi_n = f["low"].rolling(look).min(), f["high"].rolling(look).max()
    longs = (up & (lo_n <= f["ema20"]) & (lo_n >= f["ema50"] - p["tol"] * f["atr"]) & bull).to_numpy() \
        & (h4s >= (1 if p["h4"] else -1))
    shorts = (dn & (hi_n >= f["ema20"]) & (hi_n <= f["ema50"] + p["tol"] * f["atr"]) & bear).to_numpy() \
        & (h4s <= (-1 if p["h4"] else 1))
    for direction, sig in ((1, longs), (-1, shorts)):
        for i in np.flatnonzero(sig):
            if i < max(start_i, 200):
                continue
            row = f.iloc[i]
            sess = row["session"]
            if not _session_ok(pair, "D", sess, allow_tokyo):
                continue
            key = (f.index[i].date(), sess)
            if key in used:
                continue
            if p["route"] and not row["route_long_ok" if direction > 0 else "route_short_ok"]:
                continue
            win = f.iloc[max(0, i - look):i + 1]
            swing = win["low"].min() if direction > 0 else win["high"].max()
            entry = row["close"]
            dist = max(abs(entry - swing) + p["sl_atr"] * row["atr"], 0.8 * row["atr"])
            sl = entry - direction * dist
            bars = collect_barriers(pair, ctx, f, i, direction, entry)
            rr = resolve_rr(pair, "D", direction, entry, sl, bars, trend_unlock=True, max_tier=p.get("max_tier"))
            if rr is None:
                continue
            out.append(_mk(pair, "D", direction, sess, row["t_close"], "MARKET", entry, sl, rr, row["t_close"], row,
                           [f"H1 ADX {row['h1_adx']:.0f}", "H4 aligned" if p["h4"] else "H1 trend", "EMA20 pullback"]))
            used.add(key)
    return out


STRATEGIES = {"A": strategy_a, "B": strategy_b, "C": strategy_c, "D": strategy_d}


def _register_h1():
    from . import h1_strategies as H
    STRATEGIES.update(H.STRATEGIES)


def generate_setups(pair: str, strategy: str, feats: pd.DataFrame, ctx: MarketContext,
                    params: dict | None = None, start_i: int = 0, allow_tokyo: bool = True) -> list[Setup]:
    if strategy in C.H1_STRATEGIES:
        _register_h1()
        p = {**C.H1_PARAMS[strategy], **(params or {}), "tf": "H1"}
    else:
        p = {**C.STRATEGY_DEFAULTS[strategy], **(params or {})}
    tf = p.get("tf", "M15")
    if feats is None or feats.attrs.get("tf", "M15") != tf:
        base_len = len(feats) if feats is not None else None
        feats_tf = ctx.features(pair, tf)
        if base_len is not None and start_i > 0:   # translate "last N bars" to the new timeframe
            start_i = max(0, len(feats_tf) - max(1, (base_len - start_i) * 15 // C.TIMEFRAME_MINUTES[tf]))
        feats = feats_tf
    return STRATEGIES[strategy](pair, feats, ctx, p, start_i, allow_tokyo)


# =========================================================================== trade walk
def walk_trade(setup: Setup | dict, bars: pd.DataFrame) -> dict:
    """Candle-by-candle lifecycle on BID M15 bars that open after signal_time.

    Conservative fills: if SL and TP are both inside one candle, SL wins.
    Spread is charged once per trade (in R). Returns status + net R.
    """
    s = setup if isinstance(setup, dict) else setup.to_json()
    pair, d = s["pair"], s["direction"]
    meta = C.PAIRS[pair]
    entry, sl, tp = s["entry"], s["sl"], s["tp"]
    risk = abs(entry - sl)
    spread_r = meta.spread_pips * meta.pip / risk
    t_sig = pd.Timestamp(s["signal_time"])
    fill_deadline, expiry = pd.Timestamp(s["fill_deadline"]), pd.Timestamp(s["expiry"])
    filled = s["entry_type"] == "MARKET"
    fill_time = t_sig if filled else None
    be_moved = False
    stop = sl
    bar_td = pd.Timedelta(minutes=int(s.get("bar_minutes") or 15))
    be_off = float(s.get("be_offset_pips") or 0.0) * meta.pip
    future = bars[bars.index >= t_sig]
    last_close = None
    for ts, b in future.iterrows():
        close_t = ts + bar_td
        last_close = (ts, b["close"])
        if not filled:
            if ts >= fill_deadline or ts >= expiry:
                return dict(status="CANCELLED", r=0.0, exit=None, exit_time=ts.isoformat(), fill_time=None)
            # Setup ran to target without us: cancel the limit.
            ran_to_target = (b["high"] >= tp) if d > 0 else (b["low"] <= tp)
            if ran_to_target and not (b["low"] <= entry <= b["high"]):
                return dict(status="CANCELLED", r=0.0, exit=None, exit_time=ts.isoformat(), fill_time=None)
            if b["low"] <= entry <= b["high"] or (d > 0 and b["high"] < entry) or (d < 0 and b["low"] > entry):
                filled, fill_time = True, ts
                # Same-bar outcome after a limit fill: only the stop is assumed reachable.
                if (d > 0 and b["low"] <= stop) or (d < 0 and b["high"] >= stop):
                    return _close("SL_HIT", stop, ts, entry, risk, d, spread_r, fill_time)
                continue
            continue
        if ts >= expiry:
            return _close("EXPIRED", b["open"], ts, entry, risk, d, spread_r, fill_time)
        hit_sl = b["low"] <= stop if d > 0 else b["high"] >= stop
        hit_tp = b["high"] >= tp if d > 0 else b["low"] <= tp
        if hit_sl:
            return _close("BE_HIT" if be_moved else "SL_HIT", stop, ts, entry, risk, d, spread_r, fill_time)
        if hit_tp:
            return _close("TP_HIT", tp, ts, entry, risk, d, spread_r, fill_time)
        if s.get("breakeven_at_1r") and not be_moved:
            reach = (b["high"] - entry) if d > 0 else (entry - b["low"])
            if reach >= C.BREAKEVEN_TRIGGER_R * risk:
                be_moved, stop = True, entry + d * be_off
        if close_t >= expiry:
            return _close("EXPIRED", b["close"], ts, entry, risk, d, spread_r, fill_time)
    out = dict(status="ACTIVE" if filled else "PENDING", r=None, exit=None, exit_time=None,
               fill_time=fill_time.isoformat() if fill_time is not None else None, be_moved=be_moved,
               stop=stop)
    if filled and last_close is not None:
        out["floating_r"] = round((last_close[1] - entry) * d / risk - spread_r, 3)
        out["last_price"] = float(last_close[1])
    return out


def _close(status, price, ts, entry, risk, d, spread_r, fill_time) -> dict:
    r = (price - entry) * d / risk - spread_r
    return dict(status=status, r=round(float(r), 4), exit=float(price), exit_time=ts.isoformat(),
                fill_time=fill_time.isoformat() if fill_time is not None else None)


# =========================================================================== live filters
def news_blocked(pair: str, at: pd.Timestamp, events: list[dict]) -> dict | None:
    meta = C.PAIRS[pair]
    for ev in events:
        if ev["currency"] not in (meta.base, meta.quote):
            continue
        t = pd.Timestamp(ev["time"])
        if t - pd.Timedelta(minutes=C.NEWS_BLOCK_BEFORE_MIN) <= at <= t + pd.Timedelta(minutes=C.NEWS_BLOCK_AFTER_MIN):
            return ev
    return None


def apply_portfolio_rules(candidates: list[dict], already_active: list[dict]) -> list[dict]:
    """Max 2 simultaneous signals per currency; secondary correlated signals = 0.5R."""
    accepted: list[dict] = []
    book = list(already_active)
    for s in sorted(candidates, key=lambda x: -x.get("confidence", 0)):
        meta = C.PAIRS[s["pair"]]
        exposure = {cur: sum(1 for b in book if cur in (C.PAIRS[b["pair"]].base, C.PAIRS[b["pair"]].quote))
                    for cur in (meta.base, meta.quote)}
        if max(exposure.values()) >= C.MAX_SIGNALS_PER_CURRENCY:
            continue
        s["size"] = "1.0R"
        for grp in C.CORRELATION_GROUPS:
            if s["pair"] in grp and any(b["pair"] in grp and b["pair"] != s["pair"] for b in book):
                s["size"] = "0.5R CORRELATED"
        accepted.append(s)
        book.append(s)
    return accepted
