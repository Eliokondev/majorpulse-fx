"""The nine intelligence engines, vectorised in Polars/NumPy.

Every column is causal: the value on a bar depends only on that bar and earlier bars
(rolling windows look back, EWMs are recursive, swing pivots are confirmed with a lag,
higher-timeframe and funding data are joined backward on close time). Phase 2's test
mutates future bars and checks that past outputs stay bit-for-bit identical.

Historical engines (used in validation and in the model): E1, E2 (candle-delta proxy),
E3, E5, E6, E7, E8, E9. Order-book (E2 L2) and open-interest (E4) data have no public
history, so they are computed from live snapshots for telemetry only and are excluded
from every validated decision until enough snapshots accumulate to test them.
"""
from __future__ import annotations

import math

import numpy as np
import polars as pl

from backend.config import CRYPTO, DECISION_INTERVAL, asset_class

REGIMES = ["STRONG_TREND_BULL", "STRONG_TREND_BEAR", "RANGE_BOUND", "VOLATILITY_COMPRESSION", "DISORDERLY_SHOCK"]
REGIME_CODE = {r: i for i, r in enumerate(REGIMES)}
LEVERAGES = (10, 25, 50)
SWING_LAG = 3
HOUR_MS = 3_600_000


def _wilder(expr: pl.Expr, n: int) -> pl.Expr:
    return expr.ewm_mean(alpha=1.0 / n, adjust=False, min_periods=n)


def _safe_div(a: pl.Expr, b: pl.Expr) -> pl.Expr:
    return pl.when(b.abs() > 1e-12).then(a / b).otherwise(None)


def _rolling_pct_rank(values: np.ndarray, window: int) -> np.ndarray:
    out = np.full(values.shape[0], np.nan)
    if values.shape[0] < window:
        return out
    win = np.lib.stride_tricks.sliding_window_view(values, window)
    last = win[:, -1:]
    valid = ~np.isnan(win)
    rank = ((win < last) & valid).sum(axis=1) / np.maximum(valid.sum(axis=1) - 1, 1)
    rank[np.isnan(last[:, 0])] = np.nan
    out[window - 1:] = rank
    return out


def _swings(high: np.ndarray, low: np.ndarray, lag: int = SWING_LAG) -> dict[str, np.ndarray]:
    """Pivot highs/lows confirmed `lag` bars later. Returns last and previous confirmed levels."""
    n = high.shape[0]
    last_h = np.full(n, np.nan); prev_h = np.full(n, np.nan)
    last_l = np.full(n, np.nan); prev_l = np.full(n, np.nan)
    lh = ph = ll = pl_ = np.nan
    w = 2 * lag + 1
    for i in range(n):
        if i >= w - 1:
            c = i - lag
            seg_h = high[i - w + 1: i + 1]
            seg_l = low[i - w + 1: i + 1]
            if high[c] == seg_h.max() and not math.isnan(high[c]):
                ph, lh = lh, high[c]
            if low[c] == seg_l.min() and not math.isnan(low[c]):
                pl_, ll = ll, low[c]
        last_h[i], prev_h[i], last_l[i], prev_l[i] = lh, ph, ll, pl_
    return {"swing_high": last_h, "swing_high_prev": prev_h, "swing_low": last_l, "swing_low_prev": prev_l}


# ------------------------------------------------------------------ per-timeframe primitives
def base_indicators(df: pl.DataFrame, prefix: str = "") -> pl.DataFrame:
    c, h, l, o = pl.col("close"), pl.col("high"), pl.col("low"), pl.col("open")
    tr = pl.max_horizontal(h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs())
    return df.with_columns(
        c.ewm_mean(span=9, adjust=False, min_periods=9).alias(f"{prefix}ema9"),
        c.ewm_mean(span=21, adjust=False, min_periods=21).alias(f"{prefix}ema21"),
        c.ewm_mean(span=55, adjust=False, min_periods=55).alias(f"{prefix}ema55"),
        _wilder(tr, 14).alias(f"{prefix}atr"),
    )


def htf_features(df4: pl.DataFrame) -> pl.DataFrame:
    d = base_indicators(df4, "h4_")
    d = d.with_columns(
        _safe_div(pl.col("close") - pl.col("close").shift(1), pl.col("h4_atr")).alias("h4_roc1_atr"),
        _safe_div(pl.col("close") - pl.col("close").shift(6), pl.col("h4_atr")).alias("h4_roc6_atr"),
        pl.when((pl.col("h4_ema21") > pl.col("h4_ema55")) & (pl.col("close") > pl.col("h4_ema21"))).then(1)
        .when((pl.col("h4_ema21") < pl.col("h4_ema55")) & (pl.col("close") < pl.col("h4_ema21"))).then(-1)
        .otherwise(0).cast(pl.Int8).alias("h4_trend"),
        _safe_div(pl.col("h4_ema21") - pl.col("h4_ema21").shift(3), pl.col("h4_atr")).alias("h4_slope21"),
    )
    return d.select("close_ts", "h4_roc1_atr", "h4_roc6_atr", "h4_trend", "h4_slope21")


def reference_series(df: pl.DataFrame) -> pl.DataFrame:
    d = base_indicators(df)
    return d.select(
        (pl.col("ts") // HOUR_MS).alias("hour_key"),
        (pl.col("close") / pl.col("close").shift(1)).log().alias("ref_ret"),
        pl.when(pl.col("ema21") > pl.col("ema55")).then(1).when(pl.col("ema21") < pl.col("ema55")).then(-1)
        .otherwise(0).cast(pl.Int8).alias("ref_trend"),
    ).unique("hour_key", keep="last").sort("hour_key")


# ------------------------------------------------------------------ the engines
def compute_engines(symbol: str, df1: pl.DataFrame, df4: pl.DataFrame | None = None,
                    funding: pl.DataFrame | None = None, ref: pl.DataFrame | None = None) -> pl.DataFrame:
    """Build the full causal feature frame on the decision interval (1h) for one symbol."""
    if df1.height == 0:
        return df1
    cls = asset_class(symbol)
    d = base_indicators(df1.sort("ts"))
    c, h, l, o, v = pl.col("close"), pl.col("high"), pl.col("low"), pl.col("open"), pl.col("volume")
    atr = pl.col("atr")
    # Volume-based features switch to price-only fallbacks bar by bar (never by looking at
    # the whole series, which would leak future information into past rows).
    vsum20, vsum24 = v.rolling_sum(20), v.rolling_sum(24)

    # E1 momentum ------------------------------------------------------------
    delta = c - c.shift(1)
    gain = _wilder(pl.when(delta > 0).then(delta).otherwise(0.0), 14)
    loss = _wilder(pl.when(delta < 0).then(-delta).otherwise(0.0), 14)
    d = d.with_columns(
        _safe_div(c - c.shift(1), atr).alias("roc1_atr"),
        _safe_div(c - c.shift(4), atr).alias("roc4_atr"),
        _safe_div(c - c.shift(16), atr).alias("roc16_atr"),
        (c / c.shift(168)).log().alias("roc168"),
        _safe_div(pl.col("ema21") - pl.col("ema21").shift(3), atr).alias("slope21"),
        (100 - 100 / (1 + _safe_div(gain, loss))).fill_null(50.0).alias("rsi"),
        _safe_div(c - pl.col("ema21"), atr).alias("dist_ema21_atr"),
        _safe_div(pl.col("ema9") - pl.col("ema55"), atr).alias("ema_spread_atr"),
    )
    d = d.with_columns((pl.col("slope21") - pl.col("slope21").shift(3)).alias("accel21"))
    d = d.with_columns(_safe_div(v - v.rolling_mean(48), v.rolling_std(48)).alias("vol_z"))
    d = d.with_columns(
        ((c < c.rolling_min(20).shift(5)) & (pl.col("rsi") > pl.col("rsi").rolling_min(20).shift(5))).alias("rsi_bull_div"),
        ((c > c.rolling_max(20).shift(5)) & (pl.col("rsi") < pl.col("rsi").rolling_max(20).shift(5))).alias("rsi_bear_div"),
    )

    # E2 order flow (historical proxy) ---------------------------------------
    clv = _safe_div((c - l) - (h - c), h - l).fill_null(0.0)
    d = d.with_columns(clv.alias("clv"))
    d = d.with_columns(
        pl.when(vsum20 > 0).then((pl.col("clv") * v).rolling_sum(20) / vsum20)
        .otherwise(pl.col("clv").rolling_mean(20)).alias("cum_delta"))

    # E6 volatility ------------------------------------------------------------
    gk = 0.5 * (h / l).log() ** 2 - (2 * math.log(2) - 1) * (c / o).log() ** 2
    bb_mid = c.rolling_mean(20)
    bb_sd = c.rolling_std(20)
    d = d.with_columns(
        gk.rolling_mean(24).sqrt().alias("gk_vol"),
        bb_mid.alias("bb_mid"),
        _safe_div(c - bb_mid, bb_sd).alias("bb_z"),
        (bb_mid + 2 * bb_sd).alias("bb_upper"), (bb_mid - 2 * bb_sd).alias("bb_lower"),
        (c.ewm_mean(span=20, adjust=False, min_periods=20) + 1.5 * atr).alias("kc_upper"),
        (c.ewm_mean(span=20, adjust=False, min_periods=20) - 1.5 * atr).alias("kc_lower"),
        _safe_div(atr, _wilder(pl.max_horizontal(h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()), 100)).alias("atr_ratio"),
        _safe_div(h - l, atr.shift(1)).alias("range_atr"),
    )
    d = d.with_columns(
        ((pl.col("bb_upper") < pl.col("kc_upper")) & (pl.col("bb_lower") > pl.col("kc_lower"))).fill_null(False).alias("squeeze_on"),
        (pl.col("gk_vol") / pl.col("gk_vol").rolling_mean(168)).alias("gk_ratio"),
        # Target-reachability ratio: expected move over the 24-bar holding horizon / one ATR stop
        _safe_div(pl.col("gk_vol") * c * math.sqrt(24), atr).alias("trr"),
    )
    d = d.with_columns((pl.col("squeeze_on").shift(1).fill_null(False) & ~pl.col("squeeze_on")).alias("squeeze_release"))
    atr_np = d["atr"].to_numpy().astype(float)
    d = d.with_columns(pl.Series("atr_pct_rank", _rolling_pct_rank(atr_np, 500)).fill_nan(None))

    # ADX for regime ---------------------------------------------------------
    up = h - h.shift(1)
    dn = l.shift(1) - l
    plus_dm = pl.when((up > dn) & (up > 0)).then(up).otherwise(0.0)
    minus_dm = pl.when((dn > up) & (dn > 0)).then(dn).otherwise(0.0)
    d = d.with_columns(
        (100 * _safe_div(_wilder(plus_dm, 14), atr)).alias("plus_di"),
        (100 * _safe_div(_wilder(minus_dm, 14), atr)).alias("minus_di"),
    )
    dx = 100 * _safe_div((pl.col("plus_di") - pl.col("minus_di")).abs(), pl.col("plus_di") + pl.col("minus_di"))
    d = d.with_columns(_wilder(dx.fill_null(0.0), 14).alias("adx"))

    # E5 liquidation zones (estimated) and cascades ---------------------------
    sw = _swings(d["high"].to_numpy().astype(float), d["low"].to_numpy().astype(float))
    d = d.with_columns([pl.Series(k, v).fill_nan(None) for k, v in sw.items()])
    liq_up = [pl.col("swing_high") * (1 + 1 / L) for L in LEVERAGES]   # shorts' liquidation above
    liq_dn = [pl.col("swing_low") * (1 - 1 / L) for L in LEVERAGES]    # longs' liquidation below
    above = [pl.when(z > c).then(z - c) for z in liq_up] + [pl.when(z > c).then(z - c) for z in liq_dn]
    below = [pl.when(z < c).then(c - z) for z in liq_up] + [pl.when(z < c).then(c - z) for z in liq_dn]
    d = d.with_columns(
        _safe_div(pl.min_horizontal(above), atr).alias("liq_dist_up_atr"),
        _safe_div(pl.min_horizontal(below), atr).alias("liq_dist_dn_atr"),
    )
    cascade = (pl.col("range_atr") > 2.0) & (
        pl.when(pl.col("vol_z").is_not_null()).then(pl.col("vol_z") > 3.0).otherwise(pl.col("range_atr") > 2.5))
    d = d.with_columns(
        cascade.fill_null(False).alias("cascade"),
        pl.when(cascade).then((c - o).sign()).otherwise(0).fill_null(0).cast(pl.Int8).alias("cascade_dir"),
    )

    # structure helpers --------------------------------------------------------
    tp = (h + l + c) / 3
    vwap = pl.when(vsum24 > 0).then((tp * v).rolling_sum(24) / vsum24).otherwise(tp.rolling_mean(24))
    d = d.with_columns(
        h.rolling_max(20).shift(1).alias("dc_high20"), l.rolling_min(20).shift(1).alias("dc_low20"),
        h.rolling_max(24).shift(1).alias("pd_high"), l.rolling_min(24).shift(1).alias("pd_low"),
        _safe_div(c - vwap, atr).alias("vwap_dev_atr"),
        ((h.shift(1) < h.shift(2)) & (l.shift(1) > l.shift(2))).fill_null(False).alias("prev_inside"),
    )

    # E3 funding ---------------------------------------------------------------
    if cls == "crypto" and funding is not None and funding.height > 0:
        f = funding.sort("ts").with_columns(
            _safe_div(pl.col("rate") - pl.col("rate").rolling_mean(168, min_periods=48),
                      pl.col("rate").rolling_std(168, min_periods=48)).alias("funding_z"),
        ).with_columns(
            _safe_div(pl.col("rate") - pl.col("rate").shift(24), pl.col("rate").rolling_std(168, min_periods=48)).alias("funding_vel_z"),
        ).select(pl.col("ts").alias("f_ts"), pl.col("rate").alias("funding_rate"), "funding_z", "funding_vel_z")
        d = d.sort("close_ts").join_asof(f, left_on="close_ts", right_on="f_ts", strategy="backward",
                                         tolerance=3 * HOUR_MS).drop("f_ts")
    else:
        d = d.with_columns(pl.lit(None, dtype=pl.Float64).alias(x) for x in ("funding_rate", "funding_z", "funding_vel_z"))

    # higher timeframe ---------------------------------------------------------
    if df4 is not None and df4.height > 0:
        d = d.sort("close_ts").join_asof(htf_features(df4.sort("ts")).sort("close_ts"), on="close_ts", strategy="backward")
    else:
        d = d.with_columns(pl.lit(None, dtype=pl.Float64).alias("h4_roc1_atr"), pl.lit(None, dtype=pl.Float64).alias("h4_roc6_atr"),
                           pl.lit(0, dtype=pl.Int8).alias("h4_trend"), pl.lit(None, dtype=pl.Float64).alias("h4_slope21"))

    # E8 cross-market ----------------------------------------------------------
    d = d.with_columns((pl.col("ts") // HOUR_MS).alias("hour_key"), (c / c.shift(1)).log().alias("ret"))
    if ref is not None and ref.height > 0:
        d = d.join(ref, on="hour_key", how="left").sort("ts")
        d = d.with_columns(pl.col("ref_ret").fill_null(0.0), pl.col("ref_trend").forward_fill().fill_null(0))
        d = d.with_columns(
            pl.rolling_corr(pl.col("ret"), pl.col("ref_ret"), window_size=48, min_periods=24).alias("corr_ref"),
            _safe_div(pl.rolling_cov(pl.col("ret"), pl.col("ref_ret"), window_size=48, min_periods=24),
                      pl.col("ref_ret").rolling_var(48, min_periods=24)).alias("beta_ref"),
        )
    else:
        d = d.with_columns(pl.lit(0.0).alias("ref_ret"), pl.lit(0, dtype=pl.Int8).alias("ref_trend"),
                           pl.lit(None, dtype=pl.Float64).alias("corr_ref"), pl.lit(None, dtype=pl.Float64).alias("beta_ref"))
    d = d.with_columns(pl.col("corr_ref").fill_nan(None), pl.col("beta_ref").fill_nan(None))

    # E9 local shock (market-wide fraction is attached later across instruments) ----------
    d = d.with_columns(((pl.col("atr_ratio") > 2.5) | (pl.col("range_atr") > 4.0)).fill_null(False).alias("local_shock"))

    # E7 regime ------------------------------------------------------------------
    trend_up = (pl.col("adx") > 25) & (pl.col("ema21") > pl.col("ema55")) & (c > pl.col("ema21")) & (pl.col("h4_trend") >= 0)
    trend_dn = (pl.col("adx") > 25) & (pl.col("ema21") < pl.col("ema55")) & (c < pl.col("ema21")) & (pl.col("h4_trend") <= 0)
    shock_recent = pl.col("cascade").cast(pl.Int8).rolling_max(3).fill_null(0) > 0
    regime = (pl.when((pl.col("atr_ratio") > 2.0) | shock_recent).then(pl.lit("DISORDERLY_SHOCK"))
              .when(pl.col("squeeze_on") & (pl.col("atr_pct_rank") < 0.2)).then(pl.lit("VOLATILITY_COMPRESSION"))
              .when(trend_up).then(pl.lit("STRONG_TREND_BULL"))
              .when(trend_dn).then(pl.lit("STRONG_TREND_BEAR"))
              .otherwise(pl.lit("RANGE_BOUND")))
    d = d.with_columns(regime.alias("regime"))
    d = d.with_columns(pl.col("regime").replace_strict(REGIME_CODE, return_dtype=pl.Int8).alias("regime_code"))
    d = d.with_columns(
        pl.lit(symbol).alias("symbol"), pl.lit(cls).alias("asset_class"),
        ((pl.col("close_ts") + 1) // HOUR_MS % 24).cast(pl.Int8).alias("hour_utc"),
    )
    return d.sort("ts")


def attach_market_shock(frames: dict[str, pl.DataFrame]) -> dict[str, pl.DataFrame]:
    """E9: fraction of instruments in the same asset class in local shock during the same hour."""
    parts = [f.select("hour_key", "asset_class", pl.col("local_shock").cast(pl.Float64)) for f in frames.values() if f.height]
    if not parts:
        return frames
    agg = pl.concat(parts).group_by("hour_key", "asset_class").agg(
        pl.col("local_shock").mean().alias("market_shock_frac"), pl.len().alias("market_n"))
    out = {}
    for sym, f in frames.items():
        if f.height == 0:
            out[sym] = f
            continue
        g = f.drop([c for c in ("market_shock_frac", "market_n", "market_shock") if c in f.columns])
        g = g.join(agg, on=["hour_key", "asset_class"], how="left").sort("ts")
        g = g.with_columns(((pl.col("market_shock_frac") > 0.5) & (pl.col("market_n") >= 3)).fill_null(False).alias("market_shock"))
        out[sym] = g
    return out


def reference_symbol(symbol: str) -> str:
    if symbol in CRYPTO:
        return "ETH" if symbol == "BTC" else "BTC"
    return "^NDX" if symbol == "^GSPC" else "^GSPC"


def build_frames(store, symbols: list[str], since_ms: int | None = None) -> dict[str, pl.DataFrame]:
    """Load candles from the store and compute engine frames for every symbol."""
    raw1 = {s: store.candles(s, DECISION_INTERVAL, since_ms=since_ms) for s in symbols}
    needed_refs = {reference_symbol(s) for s in symbols} - set(raw1)
    for r in needed_refs:
        raw1[r] = store.candles(r, DECISION_INTERVAL, since_ms=since_ms)
    refs = {s: reference_series(df) for s, df in raw1.items() if df.height}
    frames = {}
    for s in symbols:
        df1 = raw1[s]
        if df1.height < 200:
            frames[s] = pl.DataFrame()
            continue
        df4 = store.candles(s, "4h", since_ms=None if since_ms is None else since_ms - 60 * 4 * HOUR_MS)
        fund = store.funding(s) if s in CRYPTO else None
        frames[s] = compute_engines(s, df1, df4, fund, refs.get(reference_symbol(s)))
    return attach_market_shock(frames)


# ------------------------------------------------------------------ live-only telemetry
def live_orderflow(l2: dict | None, ctx_hist: pl.DataFrame | None, last_close: float | None) -> dict:
    """E2 (L2) and E4 (open interest) from live snapshots. Telemetry only, not validated."""
    out: dict = {"l2_imbalance": None, "microprice_skew_bps": None, "spread_bps": None,
                 "oi_quadrant": "N/A", "oi_change_pct": None}
    if l2:
        out.update(l2_imbalance=l2["imbalance"], microprice_skew_bps=l2["microprice_skew_bps"], spread_bps=l2["spread_bps"])
    if ctx_hist is not None and ctx_hist.height >= 2:
        latest = ctx_hist.row(-1, named=True)
        older = ctx_hist.filter(pl.col("ts") <= latest["ts"] - HOUR_MS)
        if older.height:
            prev = older.row(-1, named=True)
            if prev["open_interest"] and latest["open_interest"] and prev["mark_px"] and latest["mark_px"]:
                doi = latest["open_interest"] / prev["open_interest"] - 1
                dpx = latest["mark_px"] / prev["mark_px"] - 1
                out["oi_change_pct"] = doi * 100
                out["oi_quadrant"] = ("LONG_BUILDUP" if dpx > 0 and doi > 0 else "SHORT_BUILDUP" if dpx < 0 and doi > 0
                                      else "SHORT_COVERING" if dpx > 0 else "LONG_UNWIND")
    return out


ENGINE_TELEMETRY = {
    "E1_momentum": ["roc1_atr", "roc4_atr", "roc16_atr", "slope21", "accel21", "rsi", "vol_z"],
    "E2_order_flow": ["clv", "cum_delta"],
    "E3_funding": ["funding_rate", "funding_z", "funding_vel_z"],
    "E5_liquidation": ["liq_dist_up_atr", "liq_dist_dn_atr", "cascade"],
    "E6_volatility": ["gk_vol", "atr", "atr_pct_rank", "squeeze_on", "trr", "bb_z"],
    "E7_regime": ["regime", "adx"],
    "E8_cross_market": ["corr_ref", "beta_ref", "ref_trend"],
    "E9_shock": ["local_shock", "market_shock", "market_shock_frac", "atr_ratio"],
}
