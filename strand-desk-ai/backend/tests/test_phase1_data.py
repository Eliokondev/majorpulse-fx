"""Gate 1: genuine data present, OHLCV constraints hold, circuit breaker works."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from backend.config import CRYPTO, CRYPTO_INTERVALS, DUCKDB_PATH, FOREX, INDICES, INTERVAL_SECONDS, MIN_BOOTSTRAP_BARS
from backend.data.store import MarketStore
from backend.data.validator import feed_status, market_open, validate_candles


@pytest.fixture(scope="module")
def store():
    assert DUCKDB_PATH.exists(), "run `python -m backend.data.store --bootstrap` first"
    s = MarketStore(read_only=True)
    yield s
    s.close()


def test_every_instrument_has_bars(store):
    summary = store.summary()
    have = {(r["symbol"], r["interval"]): r["bars"] for r in summary.iter_rows(named=True)}
    for coin in CRYPTO:
        for interval in CRYPTO_INTERVALS:
            assert have.get((coin, interval), 0) > 0, f"no {interval} bars for {coin}"
    for sym in FOREX + INDICES:
        for interval in ("1h", "4h", "1d"):
            assert have.get((sym, interval), 0) > 0, f"no {interval} bars for {sym}"


def test_crypto_history_depth(store):
    # Hyperliquid serves 5000 candles per interval; HYPE listed late 2024 so its 4h may be shorter
    for coin in CRYPTO:
        for interval in ("15m", "1h"):
            n = store.candles(coin, interval).height
            assert n >= MIN_BOOTSTRAP_BARS, f"{coin} {interval} only {n} bars"


def test_macro_hourly_depth(store):
    for sym in FOREX:
        assert store.candles(sym, "1h").height >= MIN_BOOTSTRAP_BARS, sym
    for sym in INDICES:  # ~7 session hours a day over two years
        assert store.candles(sym, "1h").height >= 1000, sym


def test_ohlcv_constraints_hold_in_store(store):
    bad = store.query_pl("""SELECT count(*) AS n FROM candles WHERE
        open <= 0 OR high <= 0 OR low <= 0 OR close <= 0 OR isnan(open) OR isnan(close)
        OR high < greatest(open, close) OR low > least(open, close) OR volume < 0""")
    assert bad["n"][0] == 0


def test_timestamps_strictly_increasing_and_aligned(store):
    for row in store.summary().iter_rows(named=True):
        df = store.candles(row["symbol"], row["interval"])
        diffs = df["ts"].diff().drop_nulls()
        assert (diffs > 0).all(), f"{row['symbol']} {row['interval']} not monotonic"
        if row["symbol"] in CRYPTO:
            step = INTERVAL_SECONDS[row["interval"]] * 1000
            assert (df["ts"] % step == 0).all()


def test_no_forming_candles_stored(store):
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    n = store.query_pl("SELECT count(*) n FROM candles WHERE close_ts >= ?", [now_ms])["n"][0]
    assert n == 0


def test_funding_and_snapshots_present(store):
    for coin in CRYPTO:
        assert store.funding(coin).height > 100, f"funding history missing for {coin}"
    assert store.query_pl("SELECT count(DISTINCT symbol) n FROM asset_ctx")["n"][0] >= len(CRYPTO) - 1
    assert store.query_pl("SELECT count(DISTINCT symbol) n FROM l2_snapshots")["n"][0] >= len(CRYPTO) - 1


def test_validator_rejects_corruption_injected_into_real_bars(store):
    real = store.candles("BTC", "1h").tail(50)
    assert validate_candles(real)[1].kept_rows == 50
    broken = real.with_row_index("i").with_columns(
        pl.when(pl.col("i") == 3).then(float("nan")).otherwise(pl.col("close")).alias("close"),
        pl.when(pl.col("i") == 7).then(-1.0).otherwise(pl.col("low")).alias("low"),
        pl.when(pl.col("i") == 11).then(pl.col("high") * 1.6).otherwise(pl.col("high")).alias("high"),
    ).drop("i")
    dup = broken.slice(20, 1)
    broken = pl.concat([broken.slice(0, 25), dup, broken.slice(25)])
    clean, rep = validate_candles(broken)
    assert rep.rejected_nan == 1 and rep.rejected_nonpositive == 1
    assert rep.rejected_wick == 1 and rep.rejected_nonmonotonic == 1
    assert clean.height == 47


def test_stale_feed_circuit_breaker(store):
    last = store.last_close_ts("BTC", "15m")
    base = datetime.fromtimestamp(last / 1000, tz=timezone.utc)
    assert feed_status("BTC", "15m", last, base + timedelta(minutes=20))["status"] == "FRESH"
    assert feed_status("BTC", "15m", last, base + timedelta(minutes=40))["status"] == "STALE_FEED"
    assert feed_status("BTC", "15m", None)["status"] == "STALE_FEED"


def test_weekend_closure_is_not_stale():
    fri_close = datetime(2026, 11, 27, 20, 59, 59, tzinfo=timezone.utc)  # last FX 1h bar of the week
    sat = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
    mon = datetime(2026, 11, 30, 3, 0, tzinfo=timezone.utc)
    assert not market_open("EURUSD=X", sat)
    assert feed_status("EURUSD=X", "1h", int(fri_close.timestamp() * 1000), sat)["status"] == "MARKET_CLOSED"
    assert feed_status("EURUSD=X", "1h", int(fri_close.timestamp() * 1000), mon)["status"] == "STALE_FEED"
    # S&P 500 after the US close is closed, not stale
    us_close = datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc)
    late = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)
    assert feed_status("^GSPC", "1h", int(us_close.timestamp() * 1000), late)["status"] == "MARKET_CLOSED"
