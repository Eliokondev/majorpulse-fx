"""Data loading, holdout guard, NY-aligned HTF bars, sessions and instrument costs.

Every HTF bar carries `vis`, the UTC time at which it has fully closed (last constituent
bar open + entry TF). Code may only use an HTF bar when `vis <= now`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

NY = "America/New_York"
DEV_START = pd.Timestamp("2020-01-01", tz="UTC")
HOLDOUT_START = pd.Timestamp("2025-12-01", tz="UTC")   # sealed: never loaded in round 7
WARMUP_START = pd.Timestamp("2019-10-01", tz="UTC")
IS_END = pd.Timestamp("2024-01-01", tz="UTC")           # IS = 2020..2023, pseudo-OOS = 2024-01..2025-11


@dataclass(frozen=True)
class Instrument:
    name: str
    pip: float            # price units per pip / point
    spread: float         # round-trip spread in pips at London/NY liquidity (standard account)
    slip: float           # stop-fill slippage in pips
    commission: float = 0.0   # extra round-trip cost in pips (0: config spreads include it)
    asian_ok: bool = False    # the spec lists the Asian session as tradeable for this symbol

    @property
    def spread_px(self) -> float:
        return self.spread * self.pip


INSTRUMENTS = {i.name: i for i in [
    Instrument("EURUSD", 1e-4, 1.5, 0.2),
    Instrument("GBPUSD", 1e-4, 1.6, 0.2),
    Instrument("USDJPY", 1e-2, 1.5, 0.2),
    Instrument("GBPJPY", 1e-2, 2.5, 0.3, asian_ok=True),
    Instrument("AUDUSD", 1e-4, 1.6, 0.2, asian_ok=True),
    Instrument("NZDUSD", 1e-4, 1.9, 0.2),
    Instrument("USDCAD", 1e-4, 1.8, 0.2),
    Instrument("USDCHF", 1e-4, 1.8, 0.2),
    Instrument("XAUUSD", 1e-2, 35.0, 10.0, asian_ok=True),   # 0.35 USD spread, 0.10 slip
    Instrument("US500", 1e-2, 60.0, 25.0),                    # 0.6 pt spread, 0.25 slip
    Instrument("NAS100", 1e-2, 180.0, 75.0),                  # 1.8 pt spread, 0.75 slip
]}
TRADEABLE = ["EURUSD", "GBPUSD", "USDJPY", "GBPJPY", "AUDUSD", "XAUUSD", "US500", "NAS100"]


def load(symbol: str, tf: int, data_dir: Path) -> pd.DataFrame:
    """Bid OHLC, UTC index, warm-up from 2019-10, hard cut before the sealed holdout."""
    df = pd.read_csv(Path(data_dir) / f"{symbol}_M{tf}.csv.gz", index_col=0)
    df.index = pd.to_datetime(df.index, utc=True)
    df = df[["open", "high", "low", "close"]].astype(float).sort_index()
    df = df[(df.index >= WARMUP_START) & (df.index < HOLDOUT_START)]
    assert df.index.max() < HOLDOUT_START, "holdout leak"
    return df


class Bars:
    """Numpy view of one timeframe with UTC open times (int64 ns) and close/visibility times."""

    def __init__(self, df: pd.DataFrame, tf_minutes: int, vis: np.ndarray | None = None):
        self.df = df
        self.t = df.index.values.astype("datetime64[ns]").astype(np.int64)
        self.o = df["open"].to_numpy()
        self.h = df["high"].to_numpy()
        self.l = df["low"].to_numpy()
        self.c = df["close"].to_numpy()
        self.tf = tf_minutes
        self.vis = vis if vis is not None else self.t + tf_minutes * 60 * 10**9
        self.n = len(df)
        self.atr = atr(self.h, self.l, self.c, 14)

    def idx_visible(self, now_ns: np.ndarray | int) -> np.ndarray | int:
        """Index of the last bar fully closed at `now_ns` (-1 if none)."""
        return np.searchsorted(self.vis, now_ns, side="right") - 1


def atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14) -> np.ndarray:
    pc = np.concatenate([[c[0]], c[:-1]])
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return pd.Series(tr).rolling(n, min_periods=1).mean().to_numpy()


def ny_local(df_index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return df_index.tz_convert(NY).tz_localize(None)


def resample_ny(ltf: pd.DataFrame, tf_minutes: int, rule: str) -> Bars:
    """HTF bars aligned to the 17:00 NY forex day. rule: '4h' or '1D'."""
    loc = ny_local(ltf.index)
    if rule == "4h":
        key = (loc - pd.Timedelta(hours=1)).floor("4h") + pd.Timedelta(hours=1)
    else:
        key = (loc - pd.Timedelta(hours=17)).floor("1D")
    g = ltf.groupby(key.values)
    out = g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
    last_t = ltf.index.to_series().groupby(key.values).max()
    first_t = ltf.index.to_series().groupby(key.values).min()
    out.index = pd.DatetimeIndex(first_t.values)          # UTC time of the first constituent
    vis = (last_t.values.astype("datetime64[ns]").astype(np.int64) + tf_minutes * 60 * 10**9)
    return Bars(out, 0, vis=vis)


def session_arrays(index: pd.DatetimeIndex, asian_ok: bool) -> dict[str, np.ndarray]:
    """Per-bar session labels from the bar's NY open time."""
    loc = ny_local(index)
    hm = loc.hour + loc.minute / 60.0
    asian = hm >= 20.0
    london = (hm >= 2.0) & (hm < 5.0)
    ny = (hm >= 7.0) & (hm < 11.0)
    dead = (hm >= 12.0) & (hm < 20.0)
    kz = london | ny | (asian & asian_ok)
    first_friday = (loc.dayofweek == 4) & (loc.day <= 7)
    news = first_friday & (hm >= 8.25) & (hm < 8.75)
    label = np.where(london, "LONDON", np.where(ny, "NEW_YORK", np.where(asian, "ASIAN", "OFF")))
    mult = np.where(london | ny, 1.0, np.where(asian, 1.5, 2.0))
    return dict(label=label, kz=kz & ~dead, news=news.to_numpy() if hasattr(news, "to_numpy") else news,
                spread_mult=mult, dow=loc.dayofweek.to_numpy(), hm=np.asarray(hm),
                asian=np.asarray(asian), date=np.asarray(loc.date))
