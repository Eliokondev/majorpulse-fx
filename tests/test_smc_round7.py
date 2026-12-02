"""Unit tests for the round-7 SMC primitives and simulator (no market data needed)."""
import numpy as np
import pandas as pd

from research.smc import primitives as P
from research.smc.data import Bars, resample_ny, session_arrays
from research.smc.sim import simulate


def test_fvg_bullish_and_75pct_rule():
    h = np.array([1.0, 1.2, 1.6, 1.7, 1.8])
    l = np.array([0.9, 1.0, 1.3, 1.5, 1.6])   # bar2: high[0]=1.0 < low[2]=1.3 -> bullish FVG [1.0,1.3]
    f = P.fvgs(h, l)
    k = np.where((f["bar"] == 2) & (f["dir"] == 1))[0][0]
    assert f["bottom"][k] == 1.0 and f["top"][k] == 1.3 and f["usable"][k] == 3
    assert f["valid"][k]                      # bar3 low 1.5 does not enter the gap
    l2 = l.copy(); l2[3] = 1.05               # bar3 fills (1.3-1.05)/0.3 = 83% > 75%
    f2 = P.fvgs(h, l2)
    k2 = np.where((f2["bar"] == 2) & (f2["dir"] == 1))[0][0]
    assert not f2["valid"][k2]


def test_fvg_bearish_zone():
    h = np.array([2.0, 1.9, 1.5, 1.45])
    l = np.array([1.8, 1.6, 1.4, 1.3])        # low[0]=1.8 > high[2]=1.5 -> bearish [1.5,1.8]
    f = P.fvgs(h, l)
    k = np.where((f["bar"] == 2) & (f["dir"] == -1))[0][0]
    assert f["top"][k] == 1.8 and f["bottom"][k] == 1.5


def test_pivot_confirmed_only_after_right_bars():
    h = np.array([1, 2, 5, 3, 2, 1, 1], float)
    l = h - 0.5
    p = P.pivots(h, l, 2)
    assert list(p["ph"]) == [2] and list(p["ph_conf"]) == [4]


def test_rolling_trend_flags_range_as_zero():
    up = np.linspace(1, 2, 200)
    assert P.rolling_trend(up, 50, 0.3)[-1] == 1
    rng = np.tile([1.0, 1.1], 100)
    assert P.rolling_trend(rng, 50, 0.3)[-1] == 0


def test_htf_bar_visible_only_after_close():
    idx = pd.date_range("2024-03-05 06:00", periods=48, freq="15min", tz="UTC")   # 01:00 NY = 06:00 UTC (EST)
    df = pd.DataFrame(dict(open=1.0, high=1.0, low=1.0, close=1.0), index=idx)
    b = resample_ny(df, 15, "4h")
    first_vis = pd.Timestamp(b.vis[0], tz="UTC")
    assert first_vis == pd.Timestamp("2024-03-05 10:00", tz="UTC")   # 01:00-05:00 NY bar closes 05:00 NY
    assert b.idx_visible(pd.Timestamp("2024-03-05 09:59", tz="UTC").value) == -1


def test_sessions_new_york_clock():
    idx = pd.DatetimeIndex(["2024-07-01 12:00", "2024-07-01 17:00", "2024-01-02 07:00"], tz="UTC")
    s = session_arrays(idx, asian_ok=False)
    # 08:00 EDT (NY), 13:00 EDT (dead zone), 02:00 EST (London)
    assert list(s["label"]) == ["NEW_YORK", "OFF", "LONDON"]
    assert list(s["kz"]) == [True, False, True]


def _sim(o, h, l, c, d, entry, sl, tp, be=0.0, spread=0.0):
    n = len(o)
    r = simulate(np.array(o, float), np.array(h, float), np.array(l, float), np.array(c, float),
                 np.full(n, spread), 0.0, 0.0, np.array([d]), np.array([0]), np.array([n]),
                 np.array([entry]), np.array([sl]), np.array([tp]), np.array([np.nan]),
                 np.array([be]), np.array([1000]))
    return [x[0] for x in r]


def test_long_tp_and_same_bar_sl_first():
    # fill bar 0, TP bar 2
    f, e, R, code = _sim([1.02, 1.01, 1.03], [1.02, 1.02, 1.07], [0.995, 1.0, 1.02], [1.01, 1.01, 1.06], 1, 1.0, 0.98, 1.06)
    assert f == 0 and code == 1 and abs(R - 3.0) < 1e-9
    # bar 1 touches both SL and TP -> SL
    f, e, R, code = _sim([1.02, 1.01], [1.02, 1.07], [0.995, 0.97], [1.01, 1.0], 1, 1.0, 0.98, 1.06)
    assert code == 2 and abs(R + 1.0) < 1e-9


def test_short_spread_charged_at_exit():
    # short fills at 1.00 on bid; TP 0.97 needs ask (bid+0.002) <= 0.97
    f, e, R, code = _sim([0.99, 0.99, 0.975], [1.0, 0.99, 0.975], [0.98, 0.975, 0.967], [0.985, 0.98, 0.97], -1,
                         1.0, 1.01, 0.97, spread=0.002)
    assert code == 1 and e == 2


def test_breakeven_moves_stop():
    f, e, R, code = _sim([1.02, 1.01, 1.04, 1.0], [1.02, 1.02, 1.045, 1.0], [0.995, 1.0, 1.03, 0.99],
                         [1.01, 1.01, 1.04, 0.99], 1, 1.0, 0.98, 1.06, be=2.0)
    assert code == 3 and abs(R) < 1e-9
