"""Spec v3 unit tests: universe, unforced targets, fix-time DST, seasonality routing, pooled quarantine.

Run: python tests/test_v3.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine import config as C  # noqa: E402
from engine import indicators as I  # noqa: E402
from engine import v3_strategies as V  # noqa: E402
from engine.validator import apply_pooled_quarantine  # noqa: E402
from research.round3 import bootstrap_p  # noqa: E402


def test_universe():
    assert len(C.PAIRS) == 28 and len(C.TRADEABLE) == 22 and len(C.G10_KEYS) == 10
    counts = {c: 0 for c in C.CURRENCIES}
    for m in C.PAIRS.values():
        counts[m.base] += 1
        counts[m.quote] += 1
    assert set(counts.values()) == {7}                       # complete, unbiased strength matrix
    assert all(C.PAIRS[k].g10 for k in C.G10_KEYS)
    assert C.CROSS_LEGS["EURJPY"] == [("EURUSD", 1), ("USDJPY", 1)]
    assert C.CROSS_LEGS["AUDCAD"] == [("AUDUSD", 1), ("USDCAD", 1)]
    assert C.CROSS_LEGS["EURGBP"] == [("EURUSD", 1), ("GBPUSD", -1)]
    assert C.PAIRS["CHFJPY"].pip == 0.01 and C.PAIRS["EURCHF"].pip == 0.0001


def test_resolver_never_forces():
    # 0.9R of runway -> target 0.83R < 1.0 -> reject
    assert V.resolve_v3("EURUSD", 1, 1.1000, 1.0990, 1.1009, 1.0, 2.0) is None
    # 1.5R of runway -> 92% = 1.38R, never beyond the barrier
    r = V.resolve_v3("EURUSD", 1, 1.1000, 1.0990, 1.1015, 1.0, 2.0)
    assert abs(r["rr"] - 1.38) < 1e-9 and r["tp"] < 1.1015
    # 5R of runway -> capped at the 2.0 maximum
    assert V.resolve_v3("EURUSD", -1, 1.1000, 1.1010, 1.0950, 1.0, 2.0)["rr"] == 2.0
    # barrier behind entry -> reject
    assert V.resolve_v3("EURUSD", 1, 1.1000, 1.0990, 1.0995, 1.0, 2.0) is None
    # min R:R 1.3 rejects a 1.2R target
    assert V.resolve_v3("EURUSD", 1, 1.1000, 1.0990, 1.10131, 1.3, 2.0) is None


def test_fix_time_dst():
    assert V.fix_time_utc(pd.Timestamp("2025-01-15")).hour == 16      # GMT
    assert V.fix_time_utc(pd.Timestamp("2025-07-15")).hour == 15      # BST
    assert V.last_weekday_of_month(pd.Timestamp("2025-05-30"))        # Friday 30 May
    assert not V.last_weekday_of_month(pd.Timestamp("2025-05-29"))


def test_seasonal_routing():
    assert V.seasonal_direction("EURUSD", "EU") == -1 and V.seasonal_direction("USDCHF", "EU") == 1
    assert V.seasonal_direction("EURGBP", "EU") == 0 and V.seasonal_direction("AUDJPY", "EU") == 0
    assert V.seasonal_direction("EURUSD", "AM") == 1 and V.seasonal_direction("USDJPY", "AM") == -1
    assert V.seasonal_direction("USDCAD", "AM") == 0 and V.seasonal_direction("CADJPY", "AM") == -1


def test_unmitigated_no_lookahead():
    idx = pd.date_range("2025-01-06", periods=16, freq="15min", tz="UTC")
    m15 = pd.DataFrame({"open": 1.0, "high": 1.0, "low": 0.99, "close": 1.0}, index=idx)
    m15.iloc[10, m15.columns.get_loc("high")] = 1.02          # 02:30 bar trades through the level
    h1 = m15.resample("1h").agg({"open": "first", "high": "max", "low": "min", "close": "last"})
    sw = pd.DataFrame([(idx[0] - pd.Timedelta(hours=3), idx[0], 1.01, "high")],
                      columns=["time", "confirm_time", "price", "kind"])
    now = pd.Timestamp("2025-01-06 02:15", tz="UTC")           # before the 02:30 bar opens
    assert I.unmitigated_levels(h1, sw, now, "high", pd.Timedelta(days=1), ltf=m15) == [1.01]
    later = pd.Timestamp("2025-01-06 02:45", tz="UTC")         # after the 02:30 bar closed
    assert I.unmitigated_levels(h1, sw, later, "high", pd.Timedelta(days=1), ltf=m15) == []


def test_pooled_quarantine():
    res = dict(strategy="D", status="ACTIVE", reasons=[], gates={})
    out = apply_pooled_quarantine(res)
    assert out["status"] == "QUARANTINED" and out["gates"]["pooled"] is False
    res = dict(strategy="T1", status="ACTIVE", reasons=[], gates={})
    assert apply_pooled_quarantine(res)["status"] == "ACTIVE"


def test_bootstrap_p():
    rng = np.random.default_rng(1)
    t = pd.date_range("2021-01-01", periods=600, freq="D", tz="UTC")
    pos = pd.DataFrame({"time": t, "r": rng.normal(0.3, 1.0, 600)})
    neg = pd.DataFrame({"time": t, "r": rng.normal(-0.1, 1.0, 600)})
    assert bootstrap_p(pos, reps=2000) < 0.001 and bootstrap_p(neg, reps=2000) > 0.5


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
