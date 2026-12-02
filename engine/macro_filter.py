"""Macro confluence gates: 8-currency strength matrix, DXY gate, cross routing.

All gates are produced as boolean columns aligned to the pair's M15 index, so
the exact same code drives the live scanner and the walk-forward backtest.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from . import indicators as I

# Each currency expressed in USD terms from the 7 USD majors: log(XXX/USD).
_USD_LEGS = {
    "EUR": ("EURUSD", +1), "GBP": ("GBPUSD", +1), "AUD": ("AUDUSD", +1), "NZD": ("NZDUSD", +1),
    "JPY": ("USDJPY", -1), "CAD": ("USDCAD", -1), "CHF": ("USDCHF", -1),
}


def currency_strength(h1: dict[str, pd.DataFrame], norm_window: int = 500) -> pd.DataFrame:
    """Strength of each G10 currency vs the other seven, on a -100..+100 scale.

    Composite of three z-scored components (4h ROC, 24h ROC, EMA20 slope), each
    measured relative to the equal-weighted basket of the other seven currencies.
    Scores are squashed with tanh so |score| > 75 means roughly a > 2-sigma move.
    """
    idx = None
    for pair, _ in _USD_LEGS.values():
        idx = h1[pair].index if idx is None else idx.intersection(h1[pair].index)
    logp = pd.DataFrame({"USD": 0.0}, index=idx)
    for cur, (pair, sign) in _USD_LEGS.items():
        logp[cur] = sign * np.log(h1[pair]["close"].reindex(idx))
    logp = logp[C.CURRENCIES]

    def relative(change: pd.DataFrame) -> pd.DataFrame:
        others_mean = (change.sum(axis=1).to_numpy()[:, None] - change.to_numpy()) / 7.0
        return pd.DataFrame(change.to_numpy() - others_mean, index=change.index, columns=change.columns)

    def zscore(df: pd.DataFrame) -> pd.DataFrame:
        pooled = df.stack().groupby(level=0).apply(lambda s: np.sqrt((s ** 2).mean()))
        scale = pooled.rolling(norm_window, min_periods=100).mean()
        return df.div(scale, axis=0)

    roc4 = zscore(relative(logp - logp.shift(4)))
    roc24 = zscore(relative(logp - logp.shift(24)))
    em = logp.apply(lambda s: I.ema(s, 20))
    slope = zscore(relative(em - em.shift(4)))
    composite = (0.4 * roc4 + 0.4 * roc24 + 0.2 * slope)
    return (100 * np.tanh(composite / 1.5)).round(1)


def currency_strength_rank(h1: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Spec v2/v3: 24h % ROC of every available pair (28 in spec v3), netted per currency (base +, quote -),
    then cross-sectionally rank-normalised to [-100, +100] (strongest = +100)."""
    idx = None
    for df in h1.values():
        idx = df.index if idx is None else idx.intersection(df.index)
    net = pd.DataFrame(0.0, index=idx, columns=C.CURRENCIES)
    cnt = {c: 0 for c in C.CURRENCIES}
    for pair, meta in C.PAIRS.items():
        if pair not in h1:          # spec v3: 28-pair matrix; tolerate a missing cross feed
            continue
        roc = h1[pair]["close"].reindex(idx).pct_change(24) * 100
        net[meta.base] += roc
        net[meta.quote] -= roc
        cnt[meta.base] += 1
        cnt[meta.quote] += 1
    for c in C.CURRENCIES:
        net[c] /= cnt[c]
    rank = net.rank(axis=1, ascending=False, method="first")      # 1 = strongest
    return (100 - (rank - 1) * 200 / 7).where(net.notna().all(axis=1)).round(1)


def strength_ranks(row: pd.Series) -> dict[str, int]:
    order = row.sort_values(ascending=False).index.tolist()
    return {cur: order.index(cur) + 1 for cur in row.index}


def strength_gates(pair: str, strength: pd.DataFrame, m15_index: pd.DatetimeIndex, ltf: int = 15) -> pd.DataFrame:
    meta = C.PAIRS[pair]
    s = strength.dropna()
    ranks = s.rank(axis=1, ascending=False, method="first")
    spread = s[meta.base] - s[meta.quote]
    base_top3, base_bot3 = ranks[meta.base] <= 3, ranks[meta.base] >= 6
    quote_top3, quote_bot3 = ranks[meta.quote] <= 3, ranks[meta.quote] >= 6
    h1 = pd.DataFrame({
        "strength_spread": spread,
        "trend_long_ok": base_top3 & quote_bot3 & (spread >= C.STRENGTH_SPREAD_MIN),
        "trend_short_ok": quote_top3 & base_bot3 & (-spread >= C.STRENGTH_SPREAD_MIN),
        # Mean reversion fades an over-extended pair: short when base is far stronger.
        "mr_short_ok": spread > C.STRENGTH_EXTREME,
        "mr_long_ok": spread < -C.STRENGTH_EXTREME,
        # Softer variants the walk-forward may select (chosen on TRAIN data only).
        "soft_long_ok": spread >= C.STRENGTH_SPREAD_SOFT,
        "soft_short_ok": -spread >= C.STRENGTH_SPREAD_SOFT,
        "mr_soft_short_ok": spread > C.STRENGTH_EXTREME_SOFT,
        "mr_soft_long_ok": spread < -C.STRENGTH_EXTREME_SOFT,
    })
    out = I.align_htf(h1, m15_index, 60, ltf)
    for col in ("trend_long_ok", "trend_short_ok", "mr_short_ok", "mr_long_ok", "soft_long_ok",
                "soft_short_ok", "mr_soft_short_ok", "mr_soft_long_ok"):
        out[col] = out[col].fillna(False).astype(bool)
    return out


# --------------------------------------------------------------------------- DXY
def dxy_state(dxy_h1: pd.DataFrame) -> pd.DataFrame:
    """Per-H1-bar USD read. usd_bear_ok / usd_bull_ok implement the spec's
    'below H1 50 EMA, rejected resistance, or bearish RSI divergence' (and inverse)."""
    c = dxy_h1["close"]
    e50 = I.ema(c, 50)
    r = I.rsi(c, 14)
    div = I.rsi_divergence(dxy_h1, r, 20)
    res = dxy_h1["high"].shift(1).rolling(20).max()
    sup = dxy_h1["low"].shift(1).rolling(20).min()
    rng = (dxy_h1["high"] - dxy_h1["low"]).replace(0, np.nan)
    reject_res = (dxy_h1["high"] >= res) & (c < res) & ((dxy_h1["high"] - c) / rng > 0.6)
    reject_sup = (dxy_h1["low"] <= sup) & (c > sup) & ((c - dxy_h1["low"]) / rng > 0.6)
    bias = np.where((c < e50) & (e50 < e50.shift(5)), -1, np.where((c > e50) & (e50 > e50.shift(5)), 1, 0))
    return pd.DataFrame({
        "dxy_close": c, "dxy_ema50": e50,
        "usd_bear_ok": (c < e50) | reject_res | div["bear"],
        "usd_bull_ok": (c > e50) | reject_sup | div["bull"],
        "dxy_bias": bias,
    }, index=dxy_h1.index)


def dxy_gates(pair: str, dxy_h1: pd.DataFrame, m15_index: pd.DatetimeIndex, ltf: int = 15) -> pd.DataFrame:
    """Long/short permission for USD majors. USD-base pairs invert the logic."""
    st = I.align_htf(dxy_state(dxy_h1)[["usd_bear_ok", "usd_bull_ok"]], m15_index, 60, ltf)
    bear = st["usd_bear_ok"].fillna(False).astype(bool)
    bull = st["usd_bull_ok"].fillna(False).astype(bool)
    if C.PAIRS[pair].base == "USD":   # USD/JPY, USD/CAD, USD/CHF
        return pd.DataFrame({"long_ok": bull, "short_ok": bear}, index=m15_index)
    return pd.DataFrame({"long_ok": bear, "short_ok": bull}, index=m15_index)


def cross_gates(pair: str, h4: dict[str, pd.DataFrame], m15_index: pd.DatetimeIndex, ltf: int = 15) -> pd.DataFrame:
    """Non-USD crosses bypass DXY and need H4 structure on the constituent USD legs:
    at least one leg aligned and no leg structurally opposed."""
    support_long, oppose_long = [], []
    for leg, sign in C.CROSS_LEGS[pair]:
        state = I.align_htf(I.htf_trend_state(h4[leg]).rename("s"), m15_index, 240, ltf)["s"].fillna(0) * sign
        support_long.append(state > 0)
        oppose_long.append(state < 0)
    long_ok = (support_long[0] | support_long[1]) & ~(oppose_long[0] | oppose_long[1])
    short_ok = (oppose_long[0] | oppose_long[1]) & ~(support_long[0] | support_long[1])
    return pd.DataFrame({"long_ok": long_ok, "short_ok": short_ok}, index=m15_index)


def macro_frame(pair: str, m15_index: pd.DatetimeIndex, strength: pd.DataFrame,
                dxy_h1: pd.DataFrame, h4: dict[str, pd.DataFrame], ltf: int = 15) -> pd.DataFrame:
    sg = strength_gates(pair, strength, m15_index, ltf)
    route = dxy_gates(pair, dxy_h1, m15_index, ltf) if C.PAIRS[pair].is_usd else cross_gates(pair, h4, m15_index, ltf)
    out = sg.copy()
    out["route_long_ok"] = route["long_ok"].to_numpy()
    out["route_short_ok"] = route["short_ok"].to_numpy()
    out["route"] = "DXY" if C.PAIRS[pair].is_usd else "H4_LEGS"
    return out
