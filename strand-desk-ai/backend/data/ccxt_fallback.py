"""CCXT public-endpoint fallback (no API keys).

Used when Hyperliquid fails or rate-limits, and for cross-exchange price checks.
Exchanges are tried in order; venues that geo-block the caller (Binance and Bybit refuse
US cloud IPs, for example) are skipped automatically.
"""
from __future__ import annotations

import time

import ccxt
import polars as pl

from backend.config import INTERVAL_SECONDS
from backend.data.hyperliquid import CANDLE_SCHEMA

EXCHANGE_ORDER = ["binance", "bybit", "kraken", "okx"]


class CcxtFallback:
    def __init__(self, exchanges: list[str] | None = None):
        self._names = exchanges or EXCHANGE_ORDER
        self._ex: dict[str, ccxt.Exchange] = {}
        self._failed: set[str] = set()

    def _get(self, name: str) -> ccxt.Exchange | None:
        if name in self._failed:
            return None
        if name not in self._ex:
            ex = getattr(ccxt, name)({"enableRateLimit": True, "timeout": 20000})
            try:
                ex.load_markets()
            except Exception:  # geo-block, outage, DNS: skip this venue for the process lifetime
                self._failed.add(name)
                return None
            self._ex[name] = ex
        return self._ex[name]

    def _symbol(self, ex: ccxt.Exchange, coin: str) -> str | None:
        for quote in ("USDT", "USD", "USDC"):
            sym = f"{coin}/{quote}"
            if sym in ex.markets:
                return sym
        return None

    def candles(self, coin: str, interval: str, min_bars: int = 1500) -> tuple[pl.DataFrame, str]:
        step_ms = INTERVAL_SECONDS[interval] * 1000
        now_ms = int(time.time() * 1000)
        for name in self._names:
            ex = self._get(name)
            if ex is None or interval not in ex.timeframes:
                continue
            sym = self._symbol(ex, coin)
            if sym is None:
                continue
            rows: dict[int, tuple] = {}
            since = now_ms - (min_bars + 5) * step_ms
            try:
                for _ in range(30):
                    batch = ex.fetch_ohlcv(sym, interval, since=since, limit=1000)
                    if not batch:
                        break
                    for t, o, h, l, c, v in batch:
                        if t + step_ms > now_ms:  # still forming
                            continue
                        rows[int(t)] = (int(t), int(t) + step_ms - 1, float(o), float(h), float(l), float(c), float(v or 0.0))
                    last = int(batch[-1][0])
                    if last + step_ms >= now_ms or last < since:
                        break
                    since = last + step_ms
            except Exception:
                continue
            if rows:
                df = pl.DataFrame(sorted(rows.values()), schema=CANDLE_SCHEMA, orient="row")
                return df, f"ccxt:{name}:{sym}"
        return pl.DataFrame(schema=CANDLE_SCHEMA), "ccxt:none"

    def cross_exchange_prices(self, coin: str) -> dict[str, float]:
        out: dict[str, float] = {}
        for name in self._names:
            ex = self._get(name)
            if ex is None:
                continue
            sym = self._symbol(ex, coin)
            if sym is None:
                continue
            try:
                t = ex.fetch_ticker(sym)
                if t.get("last"):
                    out[name] = float(t["last"])
            except Exception:
                continue
        return out
