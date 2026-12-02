"""Yahoo Finance adapter for FX, gold and indices (HTF_SESSION_MODE instruments).

Primary path is `yf.download(..., progress=False)`. If the pinned yfinance release is
refused by Yahoo (it has happened to older releases), the same Yahoo chart endpoint is read
directly with httpx. Both return genuine Yahoo bars; the source column records which one.
These instruments never get order-book or funding data.
"""
from __future__ import annotations

import logging
import time
import warnings

import httpx
import polars as pl

from backend.config import HTTP_TIMEOUT, INTERVAL_SECONDS
from backend.data.hyperliquid import CANDLE_SCHEMA

CHART_URL = "https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"
_YF_FAILURES = 0  # after two failed symbols in a row, skip yfinance for the rest of the process
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def _finish(rows: list[tuple], interval: str) -> pl.DataFrame:
    step_ms = INTERVAL_SECONDS[interval] * 1000
    now_ms = int(time.time() * 1000)
    clean = {}
    for t, o, h, l, c, v in rows:
        if t + step_ms > now_ms:  # bar still forming
            continue
        clean[int(t)] = (int(t), int(t) + step_ms - 1, float(o), float(h), float(l), float(c), float(v or 0.0))
    if not clean:
        return pl.DataFrame(schema=CANDLE_SCHEMA)
    return pl.DataFrame(sorted(clean.values()), schema=CANDLE_SCHEMA, orient="row")


def _via_yfinance(symbol: str, interval: str, period: str) -> pl.DataFrame:
    import math

    import yfinance as yf

    df = yf.download(symbol, period=period, interval=interval, progress=False,
                     auto_adjust=False, threads=False, multi_level_index=False)
    if df is None or df.empty:
        return pl.DataFrame(schema=CANDLE_SCHEMA)
    if hasattr(df.columns, "levels") and getattr(df.columns, "nlevels", 1) > 1:
        df.columns = df.columns.get_level_values(0)
    rows = []
    for ts, r in df.iterrows():
        o, h, l, c = (float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"]))
        if any(math.isnan(x) for x in (o, h, l, c)):
            rows.append((int(ts.timestamp() * 1000), o, h, l, c, 0.0))
            continue
        vol = r.get("Volume", 0.0)
        rows.append((int(ts.timestamp() * 1000), o, h, l, c, 0.0 if vol != vol else float(vol)))
    return _finish(rows, interval)


def _period_days(period: str) -> int:
    units = {"d": 1, "mo": 30, "y": 365}
    for suffix in ("mo", "d", "y"):
        if period.endswith(suffix):
            return int(period[: -len(suffix)]) * units[suffix]
    raise ValueError(f"unsupported period {period}")


def _via_chart_api(symbol: str, interval: str, period: str) -> pl.DataFrame:
    end = int(time.time())
    params = {"period1": end - _period_days(period) * 86400, "period2": end,
              "interval": interval, "includePrePost": "false"}
    with httpx.Client(timeout=HTTP_TIMEOUT, headers={"User-Agent": UA}) as client:
        resp = client.get(CHART_URL.format(symbol=symbol), params=params)
        resp.raise_for_status()
        res = resp.json()["chart"]["result"][0]
    stamps = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    rows = []
    for i, t in enumerate(stamps):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        if None in (o, h, l, c):
            continue
        rows.append((int(t) * 1000, o, h, l, c, q.get("volume", [0] * len(stamps))[i] or 0.0))
    return _finish(rows, interval)


def fetch(symbol: str, interval: str, period: str) -> tuple[pl.DataFrame, str]:
    global _YF_FAILURES
    errors = []
    if _YF_FAILURES < 2:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                df = _via_yfinance(symbol, interval, period)
            if df.height:
                _YF_FAILURES = 0
                return df, "yfinance"
            _YF_FAILURES += 1
            errors.append("yfinance: empty")
        except Exception as exc:  # recorded and the direct endpoint is tried next
            _YF_FAILURES += 1
            errors.append(f"yfinance: {exc}")
    try:
        df = _via_chart_api(symbol, interval, period)
        if df.height:
            return df, "yahoo-chart"
    except Exception as exc:
        errors.append(f"chart: {exc}")
    raise RuntimeError(f"Yahoo fetch failed for {symbol} {interval}: {'; '.join(errors) or 'empty'}")


def resample(df: pl.DataFrame, interval: str) -> pl.DataFrame:
    """Resample closed bars to a higher interval. Only complete buckets are kept."""
    step_ms = INTERVAL_SECONDS[interval] * 1000
    if df.height == 0:
        return df
    out = (
        df.with_columns((pl.col("ts") // step_ms * step_ms).alias("bucket"))
        .group_by("bucket", maintain_order=True)
        .agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
             pl.col("close").last(), pl.col("volume").sum(), pl.col("close_ts").max(), pl.len().alias("n"))
        .sort("bucket")
    )
    now_ms = int(time.time() * 1000)
    out = out.filter(pl.col("bucket") + step_ms <= now_ms)
    return out.select(pl.col("bucket").alias("ts"), pl.col("close_ts"), "open", "high", "low", "close", "volume")
