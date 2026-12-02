"""Vectorised indicators and market-structure primitives.

Look-ahead rule used everywhere: a bar's values are only usable once the bar
has CLOSED. Higher-timeframe values are joined onto M15 with `align_htf`, which
releases an H1/H4 bar only at its close time.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


# --------------------------------------------------------------------------- core
def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def _wilder(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(alpha=1.0 / n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = _wilder(d.clip(lower=0), n)
    dn = _wilder((-d).clip(lower=0), n)
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(dn != 0, 100.0)


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return _wilder(true_range(df), n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    tr = _wilder(true_range(df), n)
    plus_di = 100 * _wilder(plus_dm, n) / tr
    minus_di = 100 * _wilder(minus_dm, n) / tr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return _wilder(dx.fillna(0), n)


def bollinger(close: pd.Series, n: int = 20, dev: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    up, lo = mid + dev * sd, mid - dev * sd
    return pd.DataFrame({"mid": mid, "upper": up, "lower": lo, "width": (up - lo) / mid})


def rsi_divergence(df: pd.DataFrame, r: pd.Series, window: int = 20) -> pd.DataFrame:
    """Bearish: new price high vs prior window while RSI fails to make a new high.
    Bullish: mirror image."""
    prior_hi = df["high"].shift(1).rolling(window).max()
    prior_lo = df["low"].shift(1).rolling(window).min()
    prior_rsi_hi = r.shift(1).rolling(window).max()
    prior_rsi_lo = r.shift(1).rolling(window).min()
    return pd.DataFrame({
        "bear": (df["high"] > prior_hi) & (r < prior_rsi_hi),
        "bull": (df["low"] < prior_lo) & (r > prior_rsi_lo),
    })


# --------------------------------------------------------------------------- candles
def candle_patterns(df: pd.DataFrame, pin_ratio: float = 1.5) -> pd.DataFrame:
    o, h, l, c = df["open"], df["high"], df["low"], df["close"]
    body = (c - o).abs()
    upper = h - pd.concat([o, c], axis=1).max(axis=1)
    lower = pd.concat([o, c], axis=1).min(axis=1) - l
    po, pc = o.shift(1), c.shift(1)
    safe_body = body.where(body > 0, (h - l) * 0.05)
    return pd.DataFrame({
        "bull_engulf": (c > o) & (pc < po) & (c >= po) & (o <= pc),
        "bear_engulf": (c < o) & (pc > po) & (c <= po) & (o >= pc),
        "bull_pin": (lower >= pin_ratio * safe_body) & (lower > upper),
        "bear_pin": (upper >= pin_ratio * safe_body) & (upper > lower),
    })


# --------------------------------------------------------------------------- sessions
def minute_of_day(idx: pd.DatetimeIndex) -> np.ndarray:
    return (idx.hour * 60 + idx.minute).to_numpy()


def in_window(idx: pd.DatetimeIndex, start: int, end: int) -> np.ndarray:
    m = minute_of_day(idx)
    return (m >= start) & (m < end)


def asian_range(m15: pd.DataFrame, start: int = 0, end: int = 360) -> pd.DataFrame:
    """Asian high/low per UTC day, exposed only on bars that open after the range closes."""
    mask = in_window(m15.index, start, end)
    day = m15.index.normalize()
    asia = m15[mask]
    hi = asia["high"].groupby(asia.index.normalize()).max()
    lo = asia["low"].groupby(asia.index.normalize()).min()
    out = pd.DataFrame({"asian_high": hi.reindex(day).to_numpy(), "asian_low": lo.reindex(day).to_numpy()},
                       index=m15.index)
    after = minute_of_day(m15.index) >= end
    return out.where(pd.Series(after, index=m15.index), np.nan)


def previous_day_levels(m15: pd.DataFrame) -> pd.DataFrame:
    """PDH / PDL of the previous trading day (UTC days, weekends skipped)."""
    d = m15.resample("1D").agg({"high": "max", "low": "min"}).dropna()
    prev = d.shift(1)
    day = m15.index.normalize()
    return pd.DataFrame({"pdh": prev["high"].reindex(day).to_numpy(),
                         "pdl": prev["low"].reindex(day).to_numpy()}, index=m15.index)


# --------------------------------------------------------------------------- structure
def fair_value_gaps(df: pd.DataFrame) -> pd.DataFrame:
    """Three-candle FVG ending at bar i (known at close of i)."""
    h2, l2 = df["high"].shift(2), df["low"].shift(2)
    bull = df["low"] > h2
    bear = df["high"] < l2
    return pd.DataFrame({
        "bull": bull, "bull_top": df["low"].where(bull), "bull_bot": h2.where(bull),
        "bear": bear, "bear_top": l2.where(bear), "bear_bot": df["high"].where(bear),
    })


def swing_points(df: pd.DataFrame, k: int = 2) -> pd.DataFrame:
    """Fractal swings. Returns rows (time_of_swing, confirm_time, price, kind).

    A swing at bar i is only CONFIRMED after k more bars close, so confirm_time is
    the close of bar i+k. Consumers must filter on confirm_time <= now.
    """
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    n = len(df)
    if n < 2 * k + 1:
        return pd.DataFrame(columns=["time", "confirm_time", "price", "kind"])
    idx = df.index
    step = (idx[1] - idx[0]) if n > 1 else pd.Timedelta(minutes=15)
    rows = []
    for i in range(k, n - k):
        win_h = h[i - k:i + k + 1]
        win_l = l[i - k:i + k + 1]
        if h[i] == win_h.max() and (win_h == h[i]).sum() == 1:
            rows.append((idx[i], idx[i + k] + step, h[i], "high"))
        if l[i] == win_l.min() and (win_l == l[i]).sum() == 1:
            rows.append((idx[i], idx[i + k] + step, l[i], "low"))
    return pd.DataFrame(rows, columns=["time", "confirm_time", "price", "kind"])


def unmitigated_levels(df: pd.DataFrame, swings: pd.DataFrame, now: pd.Timestamp,
                       kind: str, lookback: pd.Timedelta, ltf: pd.DataFrame | None = None) -> list[float]:
    """Swing highs (kind='high') not yet traded through as of `now`.

    Mitigation is checked only on bars that have CLOSED by `now`: on `ltf` (M15) when given,
    otherwise on `df` bars whose close time <= now. (Fix, Dec 2026: the previous version also read
    the still-forming higher-timeframe bar, which leaked future highs/lows into the check.)"""
    s = swings[(swings["kind"] == kind) & (swings["confirm_time"] <= now)
               & (swings["time"] >= now - lookback)]
    if s.empty:
        return []
    src = ltf if ltf is not None else df
    step = (src.index[1] - src.index[0]) if len(src) > 1 else pd.Timedelta(minutes=15)
    idx = src.index
    hi, lo = src["high"].to_numpy(), src["low"].to_numpy()
    j1 = idx.searchsorted(now - step, side="right")          # bars with open <= now - step are closed
    htf_step = df.index[:50].to_series().diff().min() if len(df) > 1 else step
    out = []
    for t, price in zip(s["time"], s["price"]):
        j0 = idx.searchsorted(t + htf_step, side="left")            # first bar after the swing bar
        if kind == "high" and (j0 >= j1 or hi[j0:j1].max() < price):
            out.append(float(price))
        if kind == "low" and (j0 >= j1 or lo[j0:j1].min() > price):
            out.append(float(price))
    return out


def align_htf(htf: pd.DataFrame | pd.Series, ltf_index: pd.DatetimeIndex,
              htf_minutes: int, ltf_minutes: int = 15) -> pd.DataFrame:
    """Join higher-timeframe values onto LTF bars with zero look-ahead.

    HTF bar labelled t becomes available at t + htf_minutes; an LTF bar labelled s
    is evaluated at its close s + ltf_minutes.
    """
    frame = htf.to_frame() if isinstance(htf, pd.Series) else htf
    left = pd.DataFrame({"_t": (ltf_index + pd.Timedelta(minutes=ltf_minutes)).to_numpy()})
    right = frame.reset_index(drop=True).copy()
    right["_t"] = (frame.index + pd.Timedelta(minutes=htf_minutes)).to_numpy()
    merged = pd.merge_asof(left, right.sort_values("_t"), on="_t", direction="backward")
    merged.index = ltf_index
    return merged.drop(columns=["_t"])


def htf_trend_state(df: pd.DataFrame) -> pd.Series:
    """+1 bullish (close > EMA50 > EMA200), -1 bearish, 0 neutral."""
    e50, e200 = ema(df["close"], 50), ema(df["close"], 200)
    bull = (df["close"] > e50) & (e50 > e200)
    bear = (df["close"] < e50) & (e50 < e200)
    return pd.Series(np.select([bull, bear], [1, -1], 0), index=df.index)
