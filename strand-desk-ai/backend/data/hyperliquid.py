"""Hyperliquid public info API adapter (no API key).

POST https://api.hyperliquid.xyz/info with a JSON body. Prices arrive as strings and are
cast to float64. Only closed candles are returned: a candle whose close time `T` is not
yet in the past is dropped.
"""
from __future__ import annotations

import time
from typing import Any

import httpx
import polars as pl

from backend.config import HTTP_TIMEOUT, HYPERLIQUID_MAX_CANDLES, INTERVAL_SECONDS

INFO_URL = "https://api.hyperliquid.xyz/info"
CANDLE_SCHEMA = {
    "ts": pl.Int64, "close_ts": pl.Int64, "open": pl.Float64, "high": pl.Float64,
    "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64,
}


class HyperliquidError(RuntimeError):
    pass


class HyperliquidClient:
    # Hyperliquid allows ~1200 request-weight per minute per IP; candle and funding pages are
    # heavy (20 + items/60 or items/20), so calls are paced and 429s back off for up to ~90s.
    MIN_INTERVAL_S = 0.35
    BACKOFF_S = (2, 4, 8, 16, 30, 30)

    def __init__(self, client: httpx.Client | None = None):
        self._client = client or httpx.Client(timeout=HTTP_TIMEOUT, headers={"Content-Type": "application/json"})
        self._last_call = 0.0

    def close(self) -> None:
        self._client.close()

    def _post(self, body: dict[str, Any]) -> Any:
        last_exc: Exception | None = None
        for wait in (0, *self.BACKOFF_S):
            if wait:
                time.sleep(wait)
            gap = time.time() - self._last_call
            if gap < self.MIN_INTERVAL_S:
                time.sleep(self.MIN_INTERVAL_S - gap)
            self._last_call = time.time()
            try:
                resp = self._client.post(INFO_URL, json=body)
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_exc = HyperliquidError(f"HTTP {resp.status_code} for {body.get('type')}")
                    continue
                resp.raise_for_status()
                return resp.json()
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_exc = exc
        raise HyperliquidError(f"Hyperliquid request failed: {body.get('type')}: {last_exc}")

    # ------------------------------------------------------------ candles
    def candles(self, coin: str, interval: str, start_ms: int | None = None, end_ms: int | None = None) -> pl.DataFrame:
        step_ms = INTERVAL_SECONDS[interval] * 1000
        now_ms = int(time.time() * 1000)
        end_ms = end_ms or now_ms
        start_ms = start_ms or end_ms - HYPERLIQUID_MAX_CANDLES * step_ms
        rows: dict[int, tuple] = {}
        cursor = start_ms
        for _ in range(20):  # hard cap on pages
            data = self._post({"type": "candleSnapshot", "req": {
                "coin": coin, "interval": interval, "startTime": int(cursor), "endTime": int(end_ms)}})
            if not isinstance(data, list) or not data:
                break
            for c in data:
                close_ts = int(c["T"])
                if close_ts >= now_ms:  # still forming
                    continue
                rows[int(c["t"])] = (int(c["t"]), close_ts, float(c["o"]), float(c["h"]),
                                     float(c["l"]), float(c["c"]), float(c["v"]))
            last_open = int(data[-1]["t"])
            if last_open + step_ms >= end_ms or len(data) < 2:
                break
            nxt = last_open + step_ms
            if nxt <= cursor:
                break
            cursor = nxt
        if not rows:
            return pl.DataFrame(schema=CANDLE_SCHEMA)
        return pl.DataFrame(sorted(rows.values()), schema=CANDLE_SCHEMA, orient="row")

    # ------------------------------------------------------------ order book
    def l2_book(self, coin: str, depth: int = 10) -> dict[str, float]:
        data = self._post({"type": "l2Book", "coin": coin})
        bids, asks = data["levels"][0][:depth], data["levels"][1][:depth]
        if not bids or not asks:
            raise HyperliquidError(f"empty book for {coin}")
        bid_px, bid_sz = float(bids[0]["px"]), float(bids[0]["sz"])
        ask_px, ask_sz = float(asks[0]["px"]), float(asks[0]["sz"])
        bid_depth = sum(float(b["px"]) * float(b["sz"]) for b in bids)
        ask_depth = sum(float(a["px"]) * float(a["sz"]) for a in asks)
        mid = (bid_px + ask_px) / 2.0
        microprice = (bid_px * ask_sz + ask_px * bid_sz) / (bid_sz + ask_sz)
        return {
            "ts": int(data.get("time", time.time() * 1000)),
            "bid_depth10": bid_depth, "ask_depth10": ask_depth,
            "imbalance": (bid_depth - ask_depth) / (bid_depth + ask_depth),
            "mid": mid, "microprice": microprice,
            "microprice_skew_bps": (microprice - mid) / mid * 1e4,
            "spread_bps": (ask_px - bid_px) / mid * 1e4,
        }

    # ------------------------------------------------------------ contexts
    def asset_contexts(self) -> dict[str, dict[str, float]]:
        meta, ctxs = self._post({"type": "metaAndAssetCtxs"})
        out: dict[str, dict[str, float]] = {}
        now_ms = int(time.time() * 1000)
        for asset, ctx in zip(meta["universe"], ctxs):
            def f(key: str) -> float | None:
                val = ctx.get(key)
                return float(val) if val not in (None, "") else None
            out[asset["name"]] = {
                "ts": now_ms, "funding": f("funding"), "open_interest": f("openInterest"),
                "prev_day_px": f("prevDayPx"), "day_ntl_vlm": f("dayNtlVlm"),
                "mark_px": f("markPx"), "oracle_px": f("oraclePx"),
                "max_leverage": float(asset.get("maxLeverage", 0) or 0),
            }
        return out

    def funding_history(self, coin: str, start_ms: int, end_ms: int | None = None) -> pl.DataFrame:
        end_ms = end_ms or int(time.time() * 1000)
        rows: dict[int, tuple] = {}
        cursor = start_ms
        for _ in range(200):
            data = self._post({"type": "fundingHistory", "coin": coin, "startTime": int(cursor), "endTime": int(end_ms)})
            if not data:
                break
            for r in data:
                rows[int(r["time"])] = (int(r["time"]), float(r["fundingRate"]), float(r.get("premium") or 0.0))
            last = int(data[-1]["time"])
            if last <= cursor or len(data) < 2:
                break
            cursor = last + 1
        schema = {"ts": pl.Int64, "rate": pl.Float64, "premium": pl.Float64}
        if not rows:
            return pl.DataFrame(schema=schema)
        return pl.DataFrame(sorted(rows.values()), schema=schema, orient="row")
