"""Synthetic but internally consistent G10 market for offline tests.

Generates 8 currency log-values in USD terms with session-dependent volatility,
regime switching (trend / range) and occasional session sweeps, then derives all
10 pairs from them so crosses are arbitrage-consistent with the USD legs.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from engine import config as C

START_PRICE = {"EUR": 1.08, "GBP": 1.27, "AUD": 0.66, "NZD": 0.60, "JPY": 1 / 150, "CAD": 1 / 1.36, "CHF": 1 / 0.88}


def make_market(months: int = 18, seed: int = 1, end: pd.Timestamp | None = None) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    end = (end or pd.Timestamp.now(tz="UTC")).floor("15min")
    idx = pd.date_range(end - pd.DateOffset(months=months), end, freq="1min", tz="UTC")
    idx = idx[idx.dayofweek < 5]
    n = len(idx)
    minute = idx.hour * 60 + idx.minute
    vol = np.where((minute >= 420) & (minute < 1020), 1.6, 0.7) * 0.00004
    curs = [c for c in C.CURRENCIES if c != "USD"]
    regime_len = 60 * 24 * 3
    logv = {}
    common = rng.standard_normal(n) * 0.5
    for c in curs:
        drift = np.repeat(rng.normal(0, 1, n // regime_len + 1) * rng.choice([0, 0, 1], n // regime_len + 1),
                          regime_len)[:n] * 0.0000035
        shocks = rng.standard_normal(n) + common
        mr = np.zeros(n)
        x = np.zeros(n)
        for i in range(1, n):  # light mean reversion keeps ranges forming
            mr[i] = -0.0004 * x[i - 1]
            x[i] = x[i - 1] + drift[i] + mr[i] + vol[i] * shocks[i]
        logv[c] = np.log(START_PRICE[c]) + x
    logv["USD"] = np.zeros(n)
    out = {}
    for key, meta in C.PAIRS.items():
        px = pd.Series(np.exp(logv[meta.base] - logv[meta.quote]), index=idx)
        out[key] = px.resample("15min").ohlc().dropna()
    return out
