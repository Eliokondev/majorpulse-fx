"""DuckDB analytical store (backend/storage/market.duckdb) and the bootstrap/update CLI.

    python -m backend.data.store --bootstrap   # full genuine history for all 25 instruments
    python -m backend.data.store --update      # incremental refresh (used by the scheduler)
    python -m backend.data.store --summary     # row counts per symbol/interval
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import os
import tempfile

import duckdb
import polars as pl

from backend.config import (
    CRYPTO, CRYPTO_INTERVALS, DUCKDB_PATH, FOREX, INDICES, INTERVAL_SECONDS, MACRO_1D_PERIOD,
    MACRO_1H_PERIOD, MIN_BOOTSTRAP_BARS, all_symbols, asset_class,
)
from backend.data import yfinance_macro
from backend.data.ccxt_fallback import CcxtFallback
from backend.data.hyperliquid import HyperliquidClient
from backend.data.validator import feed_status, validate_candles

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS candles (
    symbol VARCHAR, interval VARCHAR, ts BIGINT, close_ts BIGINT,
    open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE, volume DOUBLE, source VARCHAR,
    PRIMARY KEY (symbol, interval, ts));
CREATE TABLE IF NOT EXISTS funding (
    symbol VARCHAR, ts BIGINT, rate DOUBLE, premium DOUBLE, PRIMARY KEY (symbol, ts));
CREATE TABLE IF NOT EXISTS asset_ctx (
    symbol VARCHAR, ts BIGINT, funding DOUBLE, open_interest DOUBLE, prev_day_px DOUBLE,
    day_ntl_vlm DOUBLE, mark_px DOUBLE, oracle_px DOUBLE, max_leverage DOUBLE,
    PRIMARY KEY (symbol, ts));
CREATE TABLE IF NOT EXISTS l2_snapshots (
    symbol VARCHAR, ts BIGINT, bid_depth10 DOUBLE, ask_depth10 DOUBLE, imbalance DOUBLE,
    mid DOUBLE, microprice DOUBLE, microprice_skew_bps DOUBLE, spread_bps DOUBLE,
    PRIMARY KEY (symbol, ts));
CREATE TABLE IF NOT EXISTS ingest_log (
    run_ts BIGINT, symbol VARCHAR, interval VARCHAR, source VARCHAR,
    input_rows INTEGER, kept_rows INTEGER, rejected VARCHAR, error VARCHAR);
"""


class MarketStore:
    """Thread-safe wrapper around one DuckDB connection."""

    def __init__(self, path: Path | str = DUCKDB_PATH, read_only: bool = False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.con = duckdb.connect(str(self.path), read_only=read_only)
        if not read_only:
            self.con.execute(SCHEMA_SQL)

    def close(self) -> None:
        with self._lock:
            self.con.close()

    def execute(self, sql: str, params: list | None = None):
        """Execute on a fresh cursor. DuckDB connections are not safe to share across threads,
        but each cursor is independent, so callers may fetch from the result outside the lock."""
        with self._lock:
            cur = self.con.cursor()
            return cur.execute(sql, params or [])

    def query_pl(self, sql: str, params: list | None = None) -> pl.DataFrame:
        """Run a query and return a Polars frame (row transfer; the pinned stack has no pyarrow)."""
        with self._lock:
            cur = self.con.cursor()
        cur.execute(sql, params or [])
        names = [d[0] for d in cur.description]
        rows = cur.fetchall()
        cur.close()
        if not rows:
            return pl.DataFrame({n: [] for n in names})
        return pl.DataFrame(rows, schema=names, orient="row", infer_schema_length=None)

    def insert_frame(self, table: str, frame: pl.DataFrame, select_sql: str, replace: bool = False) -> None:
        """Bulk insert a Polars frame through a temporary Parquet file (no pyarrow needed)."""
        fd, path = tempfile.mkstemp(suffix=".parquet", dir=str(self.path.parent))
        os.close(fd)
        try:
            frame.write_parquet(path)
            verb = "INSERT OR REPLACE" if replace else "INSERT"
            with self._lock:
                self.con.execute(f"{verb} INTO {table} SELECT {select_sql} FROM read_parquet(?)", [path])
        finally:
            os.unlink(path)

    # ------------------------------------------------------------ writes
    def upsert_candles(self, symbol: str, interval: str, df: pl.DataFrame, source: str) -> int:
        if df.height == 0:
            return 0
        frame = df.select("ts", "close_ts", "open", "high", "low", "close", "volume").with_columns(
            pl.lit(symbol).alias("symbol"), pl.lit(interval).alias("interval"), pl.lit(source).alias("source"))
        self.insert_frame("candles", frame, "symbol, interval, ts, close_ts, open, high, low, close, volume, source", replace=True)
        return frame.height

    def upsert_funding(self, symbol: str, df: pl.DataFrame) -> int:
        if df.height == 0:
            return 0
        frame = df.with_columns(pl.lit(symbol).alias("symbol"))
        self.insert_frame("funding", frame, "symbol, ts, rate, premium", replace=True)
        return frame.height

    def insert_ctx(self, symbol: str, ctx: dict) -> None:
        self.execute("INSERT OR REPLACE INTO asset_ctx VALUES (?,?,?,?,?,?,?,?,?)", [
            symbol, ctx["ts"], ctx["funding"], ctx["open_interest"], ctx["prev_day_px"],
            ctx["day_ntl_vlm"], ctx["mark_px"], ctx["oracle_px"], ctx["max_leverage"]])

    def insert_l2(self, symbol: str, snap: dict) -> None:
        self.execute("INSERT OR REPLACE INTO l2_snapshots VALUES (?,?,?,?,?,?,?,?,?)", [
            symbol, snap["ts"], snap["bid_depth10"], snap["ask_depth10"], snap["imbalance"],
            snap["mid"], snap["microprice"], snap["microprice_skew_bps"], snap["spread_bps"]])

    def log_ingest(self, symbol: str, interval: str, source: str, report: dict | None, error: str | None) -> None:
        self.execute("INSERT INTO ingest_log VALUES (?,?,?,?,?,?,?,?)", [
            int(time.time() * 1000), symbol, interval, source,
            (report or {}).get("input_rows", 0), (report or {}).get("kept_rows", 0),
            json.dumps(report or {}), error])

    # ------------------------------------------------------------ reads
    def candles(self, symbol: str, interval: str, since_ms: int | None = None, limit: int | None = None) -> pl.DataFrame:
        sql = "SELECT ts, close_ts, open, high, low, close, volume FROM candles WHERE symbol=? AND interval=?"
        params: list = [symbol, interval]
        if since_ms is not None:
            sql += " AND ts >= ?"
            params.append(since_ms)
        sql += " ORDER BY ts"
        df = self.query_pl(sql, params)
        if limit is not None and df.height > limit:
            df = df.tail(limit)
        return df

    def last_close_ts(self, symbol: str, interval: str) -> int | None:
        row = self.execute("SELECT max(close_ts) FROM candles WHERE symbol=? AND interval=?", [symbol, interval]).fetchone()
        return int(row[0]) if row and row[0] is not None else None

    def funding(self, symbol: str) -> pl.DataFrame:
        return self.query_pl("SELECT ts, rate, premium FROM funding WHERE symbol=? ORDER BY ts", [symbol])

    def latest_ctx(self, symbol: str) -> dict | None:
        df = self.query_pl("SELECT * FROM asset_ctx WHERE symbol=? ORDER BY ts DESC LIMIT 1", [symbol])
        return df.row(0, named=True) if df.height else None

    def latest_l2(self, symbol: str) -> dict | None:
        df = self.query_pl("SELECT * FROM l2_snapshots WHERE symbol=? ORDER BY ts DESC LIMIT 1", [symbol])
        return df.row(0, named=True) if df.height else None

    def ctx_history(self, symbol: str, limit: int = 500) -> pl.DataFrame:
        return self.query_pl("SELECT * FROM asset_ctx WHERE symbol=? ORDER BY ts DESC LIMIT ?", [symbol, limit]).sort("ts")

    def summary(self) -> pl.DataFrame:
        return self.query_pl("""SELECT symbol, interval, count(*) AS bars, min(ts) AS first_ts, max(close_ts) AS last_close_ts,
            any_value(source) AS source FROM candles GROUP BY symbol, interval ORDER BY symbol, interval""")

    def feed_statuses(self, interval_for: dict[str, str] | None = None) -> dict[str, dict]:
        out = {}
        for sym in all_symbols():
            interval = (interval_for or {}).get(sym, "15m" if asset_class(sym) == "crypto" else "1h")
            st = feed_status(sym, interval, self.last_close_ts(sym, interval))
            st["interval"] = interval
            out[sym] = st
        return out


# ------------------------------------------------------------------ ingestion
def _ingest(store: MarketStore, symbol: str, interval: str, df: pl.DataFrame, source: str) -> int:
    clean, report = validate_candles(df)
    store.upsert_candles(symbol, interval, clean, source)
    store.log_ingest(symbol, interval, source, report.as_dict(), None)
    return clean.height


def ingest_crypto(store: MarketStore, hl: HyperliquidClient, fb: CcxtFallback, coin: str,
                  incremental: bool = False, log=print) -> None:
    for interval in CRYPTO_INTERVALS:
        start_ms = None
        # bootstrap tops up a series that already holds enough history instead of refetching it
        have = store.execute("SELECT count(*) FROM candles WHERE symbol=? AND interval=?", [coin, interval]).fetchone()[0]
        if incremental or have >= MIN_BOOTSTRAP_BARS:
            last = store.last_close_ts(coin, interval)
            if last is not None:
                start_ms = last - 3 * INTERVAL_SECONDS[interval] * 1000
        source, df = "hyperliquid", None
        try:
            df = hl.candles(coin, interval, start_ms=start_ms)
        except Exception as exc:
            store.log_ingest(coin, interval, "hyperliquid", None, str(exc))
            log(f"  {coin} {interval}: hyperliquid failed ({exc}); trying ccxt")
        if df is None or df.height == 0:
            df, source = fb.candles(coin, interval, min_bars=MIN_BOOTSTRAP_BARS if not incremental else 10)
        kept = _ingest(store, coin, interval, df, source)
        log(f"  {coin:5s} {interval:>3s}: {kept:5d} bars via {source}")
    first = store.execute("SELECT min(ts) FROM candles WHERE symbol=? AND interval='1h'", [coin]).fetchone()[0]
    try:
        have_f = store.execute("SELECT count(*) FROM funding WHERE symbol=?", [coin]).fetchone()[0]
        if incremental or have_f > 100:
            last_f = store.execute("SELECT max(ts) FROM funding WHERE symbol=?", [coin]).fetchone()[0]
            start = int(last_f) + 1 if last_f else int(first or time.time() * 1000)
        else:
            start = int(first) if first else int(time.time() * 1000) - 200 * 86400 * 1000
        n = store.upsert_funding(coin, hl.funding_history(coin, start))
        if not incremental:
            log(f"  {coin:5s} funding: {n} hourly rates")
    except Exception as exc:
        store.log_ingest(coin, "funding", "hyperliquid", None, str(exc))
        log(f"  {coin} funding failed: {exc}")
    try:
        store.insert_l2(coin, hl.l2_book(coin))
    except Exception as exc:
        store.log_ingest(coin, "l2", "hyperliquid", None, str(exc))


def ingest_contexts(store: MarketStore, hl: HyperliquidClient, log=print) -> None:
    try:
        ctxs = hl.asset_contexts()
    except Exception as exc:
        store.log_ingest("*", "ctx", "hyperliquid", None, str(exc))
        log(f"  asset contexts failed: {exc}")
        return
    for coin in CRYPTO:
        if coin in ctxs:
            store.insert_ctx(coin, ctxs[coin])


def ingest_macro(store: MarketStore, symbol: str, incremental: bool = False, log=print) -> None:
    have = store.execute("SELECT count(*) FROM candles WHERE symbol=? AND interval='1h'", [symbol]).fetchone()[0]
    top_up = incremental or have >= 1000
    plan = [("1h", "7d" if top_up else MACRO_1H_PERIOD), ("1d", "1mo" if top_up else MACRO_1D_PERIOD)]
    for interval, period in plan:
        try:
            df, source = yfinance_macro.fetch(symbol, interval, period)
            kept = _ingest(store, symbol, interval, df, source)
            if not incremental:
                log(f"  {symbol:9s} {interval:>3s}: {kept:5d} bars via {source}")
        except Exception as exc:
            store.log_ingest(symbol, interval, "yahoo", None, str(exc))
            log(f"  {symbol} {interval} failed: {exc}")
    hourly = store.candles(symbol, "1h", since_ms=None if not top_up else int(time.time() * 1000) - 40 * 86400 * 1000)
    four = yfinance_macro.resample(hourly, "4h")
    store.upsert_candles(symbol, "4h", four, "resampled:1h")


def run_ingest(store: MarketStore, incremental: bool, symbols: list[str] | None = None, log=print) -> dict:
    t0 = time.time()
    hl, fb = HyperliquidClient(), CcxtFallback()
    syms = symbols or all_symbols()
    try:
        if any(s in CRYPTO for s in syms):
            ingest_contexts(store, hl, log)
        for sym in syms:
            if sym in CRYPTO:
                ingest_crypto(store, hl, fb, sym, incremental, log)
            elif sym in FOREX or sym in INDICES:
                ingest_macro(store, sym, incremental, log)
    finally:
        hl.close()
    return {"seconds": round(time.time() - t0, 1), "symbols": len(syms)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bootstrap", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--symbols", nargs="*")
    args = ap.parse_args(argv)
    store = MarketStore()
    try:
        if args.bootstrap or args.update:
            print(f"[{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}Z] {'bootstrap' if args.bootstrap else 'update'} -> {store.path}")
            res = run_ingest(store, incremental=args.update and not args.bootstrap, symbols=args.symbols)
            print(f"done in {res['seconds']}s")
        if args.summary or args.bootstrap:
            with pl.Config(tbl_rows=200, tbl_width_chars=160):
                print(store.summary())
            short = store.query_pl("""SELECT symbol, interval, count(*) n FROM candles
                WHERE interval IN ('15m','1h','4h') GROUP BY 1,2 HAVING count(*) < ?""", [MIN_BOOTSTRAP_BARS])
            if short.height:
                print("Below 1,500 bars (source history limit):")
                print(short)
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
