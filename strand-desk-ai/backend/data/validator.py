"""Data-integrity circuit breaker.

`validate_candles` rejects NaN or non-positive prices, broken OHLC geometry, non-monotonic
timestamps and single-bar wick anomalies above 25% of price.

`feed_status` marks an instrument STALE_FEED when its newest closed candle is older than
2.5 x the interval, counting only time during which the market was open (weekend FX and
gold closures and index session hours are excluded). Exchange holidays are not modelled,
so an index can read STALE_FEED on a holiday; that errs on the side of suspending signals.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl

from backend.config import INTERVAL_SECONDS, asset_class

WICK_LIMIT = 0.25
STALE_MULTIPLIER = 2.5

INDEX_SESSIONS = {
    "^NDX": ("America/New_York", dtime(9, 30), dtime(16, 0)),
    "^GSPC": ("America/New_York", dtime(9, 30), dtime(16, 0)),
    "^DJI": ("America/New_York", dtime(9, 30), dtime(16, 0)),
    "^GDAXI": ("Europe/Berlin", dtime(9, 0), dtime(17, 30)),
    "^FTSE": ("Europe/London", dtime(8, 0), dtime(16, 30)),
}


@dataclass
class ValidationReport:
    input_rows: int
    kept_rows: int
    rejected_nan: int
    rejected_nonpositive: int
    rejected_geometry: int
    rejected_nonmonotonic: int
    rejected_wick: int

    def as_dict(self) -> dict[str, int]:
        return self.__dict__.copy()


def validate_candles(df: pl.DataFrame) -> tuple[pl.DataFrame, ValidationReport]:
    n0 = df.height
    price_cols = ["open", "high", "low", "close"]
    nan_mask = pl.any_horizontal([pl.col(c).is_null() | pl.col(c).is_nan() for c in price_cols])
    d = df.filter(~nan_mask)
    r_nan = n0 - d.height

    n1 = d.height
    d = d.filter(pl.all_horizontal([pl.col(c) > 0 for c in price_cols]))
    r_pos = n1 - d.height

    n2 = d.height
    body_hi = pl.max_horizontal("open", "close")
    body_lo = pl.min_horizontal("open", "close")
    d = d.filter((pl.col("high") >= body_hi) & (pl.col("low") <= body_lo))
    r_geom = n2 - d.height

    # non-monotonic: keep only rows whose timestamp is strictly above every earlier timestamp
    n3 = d.height
    d = d.with_columns(pl.col("ts").cum_max().shift(1).alias("_prev_max"))
    d = d.filter(pl.col("_prev_max").is_null() | (pl.col("ts") > pl.col("_prev_max"))).drop("_prev_max")
    r_mono = n3 - d.height

    n4 = d.height
    upper = (pl.col("high") - pl.max_horizontal("open", "close")) / pl.col("close")
    lower = (pl.min_horizontal("open", "close") - pl.col("low")) / pl.col("close")
    d = d.filter((upper <= WICK_LIMIT) & (lower <= WICK_LIMIT))
    r_wick = n4 - d.height

    return d, ValidationReport(n0, d.height, r_nan, r_pos, r_geom, r_mono, r_wick)


# ------------------------------------------------------------------ market hours
def market_open(symbol: str, at: datetime) -> bool:
    cls = asset_class(symbol)
    if cls == "crypto":
        return True
    at = at.astimezone(timezone.utc)
    if cls in ("fx", "metal"):
        wd, hr = at.weekday(), at.hour
        if wd == 5:
            return False
        if wd == 4 and hr >= 21:
            return False
        if wd == 6 and hr < 22:
            return False
        return True
    tz_name, start, end = INDEX_SESSIONS[symbol]
    local = at.astimezone(ZoneInfo(tz_name))
    if local.weekday() >= 5:
        return False
    return start <= local.time() < end


def open_seconds_between(symbol: str, start: datetime, end: datetime, step_minutes: int = 15) -> float:
    if end <= start:
        return 0.0
    if asset_class(symbol) == "crypto":
        return (end - start).total_seconds()
    total = 0.0
    step = timedelta(minutes=step_minutes)
    cur = start
    horizon = min(end, start + timedelta(days=14))
    while cur < horizon:
        nxt = min(cur + step, horizon)
        if market_open(symbol, cur + (nxt - cur) / 2):
            total += (nxt - cur).total_seconds()
        cur = nxt
    if end > horizon:  # beyond two weeks: stale regardless
        total += (end - horizon).total_seconds()
    return total


def feed_status(symbol: str, interval: str, last_close_ms: int | None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if last_close_ms is None:
        return {"status": "STALE_FEED", "age_open_seconds": None, "limit_seconds": None, "market_open": market_open(symbol, now)}
    last = datetime.fromtimestamp(last_close_ms / 1000, tz=timezone.utc)
    age = open_seconds_between(symbol, last, now)
    limit = STALE_MULTIPLIER * INTERVAL_SECONDS[interval]
    is_open = market_open(symbol, now)
    if age > limit:
        status = "STALE_FEED"
    elif not is_open:
        status = "MARKET_CLOSED"
    else:
        status = "FRESH"
    return {"status": status, "age_open_seconds": age, "limit_seconds": limit, "market_open": is_open}
