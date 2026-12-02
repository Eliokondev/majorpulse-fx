"""Free, keyless market & calendar data with an automatic fallback chain.

Live OHLCV:   yfinance (15m)  ->  Dukascopy (15m bid)  ->  TwelveData (only if
              TWELVEDATA_API_KEY is set; optional free tier)
History:      Dukascopy M15 bid candles, cached incrementally in .cache/
Sanity check: Frankfurter (ECB) daily reference rates
DXY:          yfinance DX-Y.NYB  ->  synthetic basket from 5 USD legs
Calendar:     ForexFactory weekly JSON (faireconomy mirrors), cached in data/news.json

All frames are UTC-indexed DataFrames with columns open/high/low/close.
H1/H4 are always resampled from M15 so every timeframe shares one source.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests

from . import config as C

log = logging.getLogger("majorpulse.data")
UA = {"User-Agent": "MajorPulseFX/1.0 (+github actions)"}
OHLC = ["open", "high", "low", "close"]


# --------------------------------------------------------------------------- utils
def _retry(fn, attempts: int = 3, delay: float = 2.0):
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - network code: any failure -> retry
            last = exc
            log.warning("attempt %d/%d failed: %s", i + 1, attempts, exc)
            time.sleep(delay * (i + 1))
    raise last  # type: ignore[misc]


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=OHLC)
    df = df.copy()
    df.columns = [str(c).lower() for c in df.columns]
    df = df[OHLC].astype(float)
    if df.index.tz is None:
        df.index = df.index.tz_localize("UTC")
    else:
        df.index = df.index.tz_convert("UTC")
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.replace([np.inf, -np.inf], np.nan).dropna()
    df = df[(df["high"] >= df["low"]) & (df["close"] > 0)]
    # Drop flat zero-range weekend bars that some feeds emit.
    df = df[~((df["high"] == df["low"]) & (df.index.dayofweek >= 5))]
    return df


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}
    )
    return out.dropna()


def drop_incomplete_last_bar(df: pd.DataFrame, minutes: int = 15, now: datetime | None = None) -> pd.DataFrame:
    """Engine only ever acts on CLOSED candles."""
    if df.empty:
        return df
    now = now or datetime.now(timezone.utc)
    if df.index[-1] + pd.Timedelta(minutes=minutes) > pd.Timestamp(now):
        return df.iloc[:-1]
    return df


# --------------------------------------------------------------------------- sources
def fetch_yahoo(symbol: str, interval: str = "15m", period: str = "60d") -> pd.DataFrame:
    import yfinance as yf

    def go():
        df = yf.download(symbol, interval=interval, period=period, progress=False,
                         auto_adjust=False, threads=False)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if df.empty:
            raise RuntimeError(f"yahoo returned no rows for {symbol}")
        return df

    return _clean(_retry(go))


def fetch_dukascopy(code: str, start: datetime, end: datetime, minutes: int = 15) -> pd.DataFrame:
    import dukascopy_python as dk

    def go():
        candles = dk.fetch_candles(code, minutes, dk.TimeUnit.MINUTE, dk.OfferSide.BID, start, end)
        df = dk.to_dataframe(candles)
        if df.empty:
            raise RuntimeError(f"dukascopy returned no rows for {code}")
        return df

    return _clean(_retry(go))


def fetch_twelvedata(pair_symbol: str, interval: str = "15min", outputsize: int = 5000) -> pd.DataFrame:
    key = os.environ.get("TWELVEDATA_API_KEY")
    if not key:
        raise RuntimeError("TWELVEDATA_API_KEY not set (optional source)")

    def go():
        r = requests.get("https://api.twelvedata.com/time_series", headers=UA, timeout=20, params={
            "symbol": pair_symbol, "interval": interval, "outputsize": outputsize,
            "timezone": "UTC", "apikey": key, "format": "JSON"})
        r.raise_for_status()
        js = r.json()
        if js.get("status") != "ok":
            raise RuntimeError(js.get("message", "twelvedata error"))
        df = pd.DataFrame(js["values"])
        df.index = pd.to_datetime(df.pop("datetime"), utc=True)
        return df

    return _clean(_retry(go))


_FRANKFURTER_CACHE: dict = {}


def frankfurter_reference(pair: str) -> float | None:
    """Latest ECB reference rate (daily). Used only as a feed sanity anchor."""
    meta = C.PAIRS[pair]
    if not _FRANKFURTER_CACHE:
        try:
            r = requests.get("https://api.frankfurter.app/latest", params={"from": "USD"},
                             headers=UA, timeout=15)
            r.raise_for_status()
            rates = r.json()["rates"]
            rates["USD"] = 1.0
            _FRANKFURTER_CACHE.update(rates)
        except Exception as exc:  # noqa: BLE001
            log.info("frankfurter unavailable: %s", exc)
            return None
    try:
        return _FRANKFURTER_CACHE[meta.quote] / _FRANKFURTER_CACHE[meta.base]
    except (KeyError, ZeroDivisionError):
        return None


def _sane(pair: str, df: pd.DataFrame, tolerance: float = 0.03) -> bool:
    if df.empty or len(df) < 300:
        return False
    ref = frankfurter_reference(pair)
    if ref is None:
        return True
    return abs(df["close"].iloc[-1] / ref - 1) < tolerance


def fetch_live_m15(pair: str, days: int = 60) -> tuple[pd.DataFrame, str]:
    """Most recent ~60 days of closed M15 candles + the name of the source used."""
    meta = C.PAIRS[pair]
    end = datetime.now(timezone.utc)
    chain = [
        ("yahoo", lambda: fetch_yahoo(meta.yahoo, "15m", f"{min(days, 59)}d")),
        ("dukascopy", lambda: fetch_dukascopy(meta.dukascopy, end - timedelta(days=days), end)),
        ("twelvedata", lambda: fetch_twelvedata(meta.symbol)),
    ]
    for name, fn in chain:
        try:
            df = fn()
            if _sane(pair, df):
                return drop_incomplete_last_bar(df), name
            log.warning("%s: %s data failed sanity check", pair, name)
        except Exception as exc:  # noqa: BLE001
            log.warning("%s: source %s failed: %s", pair, name, exc)
    raise RuntimeError(f"all data sources failed for {pair}")


def fetch_history_m15(pair: str, months: int) -> pd.DataFrame:
    """Dukascopy M15 history with an incremental on-disk cache (actions/cache keeps it)."""
    meta = C.PAIRS[pair]
    C.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = C.CACHE_DIR / f"{pair}_M15.csv.gz"
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start = end - timedelta(days=int(months * 30.5) + 7)
    cached = pd.DataFrame(columns=OHLC)
    if path.exists():
        cached = pd.read_csv(path, index_col=0, parse_dates=True)
        cached.index = pd.to_datetime(cached.index, utc=True)
    fetch_from = start
    if not cached.empty and cached.index[0] <= pd.Timestamp(start) + pd.Timedelta(days=7):
        fetch_from = cached.index[-1].to_pydatetime() - timedelta(hours=2)
    chunks = []
    cursor = fetch_from
    while cursor < end:  # monthly chunks keep each request small & retryable
        stop = min(cursor + timedelta(days=31), end)
        try:
            chunks.append(fetch_dukascopy(meta.dukascopy, cursor, stop))
        except Exception as exc:  # noqa: BLE001
            log.warning("%s history chunk %s failed: %s", pair, cursor.date(), exc)
        cursor = stop
    df = _clean(pd.concat([cached, *chunks]) if chunks else cached)
    df = df[df.index >= pd.Timestamp(start)]
    if not df.empty:
        df.to_csv(path, compression="gzip")
    return drop_incomplete_last_bar(df)


# --------------------------------------------------------------------------- DXY
def synthetic_dxy(closes: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """ICE DXY formula on the 5 available legs (SEK omitted, constant rescaled)."""
    parts = []
    for pair, w in C.DXY_WEIGHTS.items():
        parts.append(np.log(closes[pair][OHLC]) * w)
    idx = parts[0].index
    for p in parts[1:]:
        idx = idx.intersection(p.index)
    total = sum(p.loc[idx] for p in parts)
    dxy = np.exp(total) * C.DXY_CONST
    # high/low of a weighted basket are not the basket of highs/lows; rebuild a
    # consistent bar from open/close and bound it by the extremes.
    o, c = dxy["open"], dxy["close"]
    hi = pd.concat([dxy["high"], dxy["low"], o, c], axis=1).max(axis=1)
    lo = pd.concat([dxy["high"], dxy["low"], o, c], axis=1).min(axis=1)
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c})


def fetch_dxy_h1(m15_by_pair: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, str]:
    try:
        df = fetch_yahoo(C.DXY_YAHOO, "60m", "60d")
        if len(df) > 250:
            return drop_incomplete_last_bar(resample(df, "1h"), 60), "yahoo"
    except Exception as exc:  # noqa: BLE001
        log.warning("DXY yahoo failed, using synthetic basket: %s", exc)
    return resample(synthetic_dxy(m15_by_pair), "1h"), "synthetic"


# --------------------------------------------------------------------------- calendar
CALENDAR_URLS = [
    "https://nfs.faireconomy.media/ff_calendar_thisweek.json",
    "https://cdn-nfs.faireconomy.media/ff_calendar_thisweek.json",
]


def fetch_calendar() -> dict:
    """High-impact G10 events for the current week. Falls back to cached copy.

    Returns {"events": [...], "source": str, "ok": bool, "fetched_at": iso}.
    """
    events = None
    source = None
    for url in CALENDAR_URLS:
        try:
            r = _retry(lambda u=url: requests.get(u, headers=UA, timeout=20), attempts=2)
            r.raise_for_status()
            raw = r.json()
            events = []
            for ev in raw:
                cur = (ev.get("country") or "").upper()
                if ev.get("impact") != "High" or cur not in C.CURRENCIES:
                    continue
                try:
                    ts = pd.Timestamp(ev["date"]).tz_convert("UTC")
                except Exception:  # noqa: BLE001
                    continue
                events.append({"time": ts.isoformat(), "currency": cur, "title": ev.get("title", ""),
                               "forecast": ev.get("forecast", ""), "previous": ev.get("previous", "")})
            source = url
            break
        except Exception as exc:  # noqa: BLE001
            log.warning("calendar %s failed: %s", url, exc)
    now = datetime.now(timezone.utc)
    if events is not None:
        payload = {"events": sorted(events, key=lambda e: e["time"]), "source": source, "ok": True,
                   "fetched_at": now.isoformat()}
        C.PATHS.news.parent.mkdir(parents=True, exist_ok=True)
        C.PATHS.news.write_text(json.dumps(payload, indent=1))
        return payload
    if C.PATHS.news.exists():
        cached = json.loads(C.PATHS.news.read_text())
        age = now - pd.Timestamp(cached.get("fetched_at", "1970-01-01T00:00:00+00:00")).to_pydatetime()
        if age < timedelta(days=6):
            cached["ok"] = True
            cached["source"] = f"cache ({cached.get('source')})"
            return cached
    # No calendar at all: the engine fails CLOSED (blocks new signals) rather than
    # trading blind into a possible red-folder release.
    return {"events": [], "source": None, "ok": False, "fetched_at": now.isoformat()}
