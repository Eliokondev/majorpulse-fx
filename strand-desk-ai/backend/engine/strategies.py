"""Eight strategy families and the regime routing engine.

A family is a fixed, pre-registered trigger on closed decision bars plus a stop rule. The
routing engine allows a family only in the regimes it was designed for. Entries are taken
at the next bar's open, the stop is a fixed price distance, and each R:R tier places its
target at `reward x stop distance` from entry. Nothing here is fitted to data.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import polars as pl

from backend.config import GATES
from backend.engine.strands import STRAND_COLS, contradiction_expr

c, h, l, o = pl.col("close"), pl.col("high"), pl.col("low"), pl.col("open")
ATR = pl.col("atr")
TREND = {"STRONG_TREND_BULL", "STRONG_TREND_BEAR"}
ALL_BUT_SHOCK = {"STRONG_TREND_BULL", "STRONG_TREND_BEAR", "RANGE_BOUND", "VOLATILITY_COMPRESSION"}
WARMUP_BARS = 200


@dataclass(frozen=True)
class Family:
    code: str
    name: str
    description: str
    regimes: frozenset
    long_when: pl.Expr = field(compare=False)
    short_when: pl.Expr = field(compare=False)
    stop_long: pl.Expr = field(compare=False)
    stop_short: pl.Expr = field(compare=False)
    crypto_only: bool = False

    def meta(self) -> dict:
        return {"code": self.code, "name": self.name, "description": self.description,
                "regimes": sorted(self.regimes), "crypto_only": self.crypto_only}


def _clip_atr(dist: pl.Expr, lo: float, hi: float) -> pl.Expr:
    return pl.min_horizontal(pl.max_horizontal(dist, lo * ATR), hi * ATR)


FAMILIES: list[Family] = [
    Family("F1", "Trend Pullback", "EMA21 pullback in a strong trend, closing back on the trend side",
           frozenset(TREND),
           (pl.col("regime") == "STRONG_TREND_BULL") & (pl.col("s_s19") == 1) & (c > o),
           (pl.col("regime") == "STRONG_TREND_BEAR") & (pl.col("s_s19") == -1) & (c < o),
           1.2 * ATR, 1.2 * ATR),
    Family("F2", "Breakout Momentum", "Close through the 20-bar Donchian band with participation",
           frozenset(ALL_BUT_SHOCK),
           (c > pl.col("dc_high20")) & ((pl.col("vol_z") > 1.0) | (pl.col("vol_z").is_null() & (pl.col("range_atr") > 1.2))),
           (c < pl.col("dc_low20")) & ((pl.col("vol_z") > 1.0) | (pl.col("vol_z").is_null() & (pl.col("range_atr") > 1.2))),
           1.0 * ATR, 1.0 * ATR),
    Family("F3", "Squeeze Expansion", "First bar out of a Bollinger-inside-Keltner squeeze with a real body",
           frozenset(ALL_BUT_SHOCK),
           pl.col("squeeze_release") & (c > pl.col("bb_mid")) & ((c - o) > 0.5 * ATR),
           pl.col("squeeze_release") & (c < pl.col("bb_mid")) & ((o - c) > 0.5 * ATR),
           1.0 * ATR, 1.0 * ATR),
    Family("F4", "Range Mean Reversion", "Two-sigma Bollinger excursion in a range that closes off its extreme",
           frozenset({"RANGE_BOUND"}),
           (pl.col("bb_z") < -2) & (pl.col("clv") > 0),
           (pl.col("bb_z") > 2) & (pl.col("clv") < 0),
           1.0 * ATR, 1.0 * ATR),
    Family("F5", "Liquidity Sweep Reversal", "Sweep of the prior 24-bar extreme that closes back inside",
           frozenset(ALL_BUT_SHOCK),
           (pl.col("s_s23") == 1),
           (pl.col("s_s23") == -1),
           _clip_atr(c - l + 0.2 * ATR, 0.5, 2.0), _clip_atr(h - c + 0.2 * ATR, 0.5, 2.0)),
    Family("F6", "Funding Contrarian", "Crowded funding (7-day z beyond 2) with a rejection candle against the crowd",
           frozenset(ALL_BUT_SHOCK),
           (pl.col("funding_z") < -2) & (c > o) & (pl.col("roc4_atr") < 0),
           (pl.col("funding_z") > 2) & (c < o) & (pl.col("roc4_atr") > 0),
           1.2 * ATR, 1.2 * ATR, crypto_only=True),
    Family("F7", "Cascade Exhaustion Fade", "Fade a range/volume cascade once the next bar closes against it",
           frozenset(ALL_BUT_SHOCK | {"DISORDERLY_SHOCK"}),
           (pl.col("cascade_dir").shift(1) == -1) & (pl.col("clv") > 0.3),
           (pl.col("cascade_dir").shift(1) == 1) & (pl.col("clv") < -0.3),
           1.5 * ATR, 1.5 * ATR),
    Family("F8", "Cross-Market Confluence", "EMA9 reclaim when own trend, 7-day momentum and the correlated reference all agree",
           frozenset(ALL_BUT_SHOCK),
           (c > pl.col("ema9")) & (c.shift(1) <= pl.col("ema9").shift(1)) & (pl.col("s_s01") == 1)
           & (pl.col("s_s26") == 1) & (pl.col("s_s18") == 1),
           (c < pl.col("ema9")) & (c.shift(1) >= pl.col("ema9").shift(1)) & (pl.col("s_s01") == -1)
           & (pl.col("s_s26") == -1) & (pl.col("s_s18") == -1),
           1.2 * ATR, 1.2 * ATR),
]
FAMILY_BY_CODE = {f.code: f for f in FAMILIES}
FAMILY_CODES = [f.code for f in FAMILIES]


def route(regime: str) -> list[str]:
    """Regime routing: which families may fire in this regime."""
    return [f.code for f in FAMILIES if regime in f.regimes]


def generate_candidates(frame: pl.DataFrame, only_last: bool = False) -> pl.DataFrame:
    """All family triggers on a symbol's frame, after the shared policy filters.

    Policy filters: warm-up complete, ATR known, routed regime, no market-wide shock (E9),
    and a contradiction ratio of at most 0.35 across the validated strands.
    """
    if frame.height == 0:
        return pl.DataFrame()
    d = frame.with_row_index("bar_idx")
    is_crypto = d["asset_class"][0] == "crypto"
    parts = []
    for fam in FAMILIES:
        if fam.crypto_only and not is_crypto:
            continue
        sig = d.with_columns(
            pl.when(fam.long_when.fill_null(False)).then(1).when(fam.short_when.fill_null(False)).then(-1)
            .otherwise(0).cast(pl.Int8).alias("direction"),
        ).with_columns(
            pl.when(pl.col("direction") == 1).then(fam.stop_long).otherwise(fam.stop_short).alias("stop_dist"),
        )
        if only_last:
            sig = sig.tail(1)
        sig = sig.filter(
            (pl.col("direction") != 0) & (pl.col("bar_idx") >= WARMUP_BARS) & pl.col("atr").is_not_null()
            & (pl.col("stop_dist") > 0) & pl.col("regime").is_in(list(fam.regimes)) & ~pl.col("market_shock"),
        )
        if sig.height == 0:
            continue
        sig = sig.with_columns(
            pl.lit(fam.code).alias("family"),
            contradiction_expr(pl.col("direction")).alias("contradiction"),
            (pl.col("stop_dist") / ATR).alias("stop_atr"),
        )
        parts.append(sig)
    if not parts:
        return pl.DataFrame()
    out = pl.concat(parts, how="diagonal_relaxed")
    out = out.with_columns((pl.col("contradiction") <= GATES.contradiction_max).alias("passes_contradiction"))
    return out.sort("ts", "family")


# Features the calibration model sees. Directional features are multiplied by the trade
# direction so the model learns "aligned with the trade" rather than "up".
SIGNED_FEATURES = ["roc1_atr", "roc4_atr", "roc16_atr", "roc168", "slope21", "accel21", "dist_ema21_atr",
                   "ema_spread_atr", "clv", "cum_delta", "bb_z", "vwap_dev_atr", "funding_z", "funding_vel_z",
                   "h4_roc1_atr", "h4_roc6_atr", "h4_slope21", "h4_trend", "ref_trend", "cascade_dir"]
UNSIGNED_FEATURES = ["rsi_centered", "vol_z", "gk_ratio", "atr_pct_rank", "trr", "range_atr", "atr_ratio", "adx",
                     "corr_ref", "beta_ref", "contradiction", "stop_atr", "regime_code", "hour_utc",
                     "liq_toward_atr", "liq_away_atr", "squeeze_on_i", "market_shock_frac"]
CATEGORICAL = ["family_code", "asset_code"]
FEATURES = [f"a_{x}" for x in SIGNED_FEATURES] + UNSIGNED_FEATURES + [f"a_{x}" for x in STRAND_COLS] + CATEGORICAL
ASSET_CODE = {"crypto": 0, "fx": 1, "metal": 2, "index": 3}


def model_matrix(cands: pl.DataFrame) -> pl.DataFrame:
    d = pl.col("direction").cast(pl.Float64)
    exprs = [(pl.col(x).cast(pl.Float64) * d).alias(f"a_{x}") for x in SIGNED_FEATURES]
    exprs += [(pl.col(x).cast(pl.Float64) * d).alias(f"a_{x}") for x in STRAND_COLS]
    exprs += [
        ((pl.col("rsi") - 50) * d).alias("rsi_centered"),
        pl.when(pl.col("direction") == 1).then(pl.col("liq_dist_up_atr")).otherwise(pl.col("liq_dist_dn_atr")).alias("liq_toward_atr"),
        pl.when(pl.col("direction") == 1).then(pl.col("liq_dist_dn_atr")).otherwise(pl.col("liq_dist_up_atr")).alias("liq_away_atr"),
        pl.col("squeeze_on").cast(pl.Float64).alias("squeeze_on_i"),
        pl.col("family").replace_strict({f: i for i, f in enumerate(FAMILY_CODES)}, return_dtype=pl.Int32).alias("family_code"),
        pl.col("asset_class").replace_strict(ASSET_CODE, return_dtype=pl.Int32).alias("asset_code"),
    ]
    m = cands.with_columns(exprs)
    m = m.with_columns([pl.col(x).cast(pl.Float64) for x in FEATURES if x not in CATEGORICAL])
    return m.select(FEATURES)
