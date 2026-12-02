"""Signal Strands: small, separately interpretable directional votes built from engine output.

Each strand maps a bar to -1 / 0 / +1. Strands S01-S26 use only historically available
data and are validated; S27-S30 need live order-book or open-interest snapshots and are
marked `validated=False`, shown as telemetry and kept out of every decision.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import polars as pl


@dataclass(frozen=True)
class Strand:
    id: str
    name: str
    engine: str
    kind: str            # "trend", "reversion", "flow", "context"
    description: str
    formula: str
    data: str
    validated: bool = True

    def as_dict(self) -> dict:
        return asdict(self)


def _sign(expr: pl.Expr) -> pl.Expr:
    return pl.when(expr > 0).then(1).when(expr < 0).then(-1).otherwise(0)


def _vote(long_cond: pl.Expr, short_cond: pl.Expr) -> pl.Expr:
    return pl.when(long_cond).then(1).when(short_cond).then(-1).otherwise(0)


c, h, l, o = pl.col("close"), pl.col("high"), pl.col("low"), pl.col("open")

STRANDS: list[tuple[Strand, pl.Expr]] = [
    (Strand("S01", "EMA stack", "E1", "trend", "EMA 9/21/55 fully ordered", "sign of ordered EMA(9)>EMA(21)>EMA(55)", "OHLCV"),
     _vote((pl.col("ema9") > pl.col("ema21")) & (pl.col("ema21") > pl.col("ema55")),
           (pl.col("ema9") < pl.col("ema21")) & (pl.col("ema21") < pl.col("ema55")))),
    (Strand("S02", "Slope acceleration", "E1", "trend", "EMA21 slope and its acceleration agree", "sign(slope21) if sign(accel21)==sign(slope21)", "OHLCV"),
     pl.when(_sign(pl.col("slope21")) == _sign(pl.col("accel21"))).then(_sign(pl.col("slope21"))).otherwise(0)),
    (Strand("S03", "Multi-horizon ROC", "E1", "trend", "1h, 4h and 16h rate of change agree", "all(sign(ROC_k)) for k in 1,4,16 bars", "OHLCV"),
     _vote((pl.col("roc1_atr") > 0) & (pl.col("roc4_atr") > 0) & (pl.col("roc16_atr") > 0),
           (pl.col("roc1_atr") < 0) & (pl.col("roc4_atr") < 0) & (pl.col("roc16_atr") < 0))),
    (Strand("S04", "RSI divergence", "E1", "reversion", "Price makes a new 20-bar extreme that RSI(14) does not confirm", "close<min20[t-5] & RSI>minRSI20[t-5] (bull)", "OHLCV"),
     _vote(pl.col("rsi_bull_div"), pl.col("rsi_bear_div"))),
    (Strand("S05", "RSI regime", "E1", "trend", "RSI(14) above 55 or below 45", "+1 RSI>55, -1 RSI<45", "OHLCV"),
     _vote(pl.col("rsi") > 55, pl.col("rsi") < 45)),
    (Strand("S06", "Volume thrust", "E1", "flow", "Candle direction on a volume z-score above 1.5", "sign(close-open) if volZ48>1.5", "OHLCV with volume"),
     pl.when(pl.col("vol_z") > 1.5).then(_sign(c - o)).otherwise(0)),
    (Strand("S07", "Candle delta proxy", "E2", "flow", "Volume-weighted close-location value over 20 bars", "sign(sum(CLV*vol)/sum(vol)) if |.|>0.15", "OHLCV"),
     pl.when(pl.col("cum_delta").abs() > 0.15).then(_sign(pl.col("cum_delta"))).otherwise(0)),
    (Strand("S08", "Donchian breakout", "E1", "trend", "Close beyond the prior 20-bar high or low", "+1 close>max(high,20)[t-1]", "OHLCV"),
     _vote(c > pl.col("dc_high20"), c < pl.col("dc_low20"))),
    (Strand("S09", "Bollinger reversion", "E6", "reversion", "Close beyond 2 standard deviations of the 20-bar mean", "-sign(bbZ) if |bbZ|>2", "OHLCV"),
     _vote(pl.col("bb_z") < -2, pl.col("bb_z") > 2)),
    (Strand("S10", "Squeeze release", "E6", "trend", "Bollinger bands leave the Keltner channel", "sign(close-BBmid) on release bar", "OHLCV"),
     pl.when(pl.col("squeeze_release")).then(_sign(c - pl.col("bb_mid"))).otherwise(0)),
    (Strand("S11", "Garman-Klass expansion", "E6", "trend", "Volatility expanding 50% above its weekly mean, with direction", "sign(ROC4) if GK/GK168>1.5", "OHLCV"),
     pl.when(pl.col("gk_ratio") > 1.5).then(_sign(pl.col("roc4_atr"))).otherwise(0)),
    (Strand("S12", "4h trend", "E1", "trend", "4h EMA21 over EMA55 with price on the same side", "h4_trend", "OHLCV 4h"),
     pl.col("h4_trend").cast(pl.Int32)),
    (Strand("S13", "Funding contrarian", "E3", "reversion", "Crowded funding (7-day z beyond 2) fades", "-sign(fundingZ) if |fundingZ|>2", "Hyperliquid funding"),
     pl.when(pl.col("funding_z").abs() > 2).then(-_sign(pl.col("funding_z"))).otherwise(0)),
    (Strand("S14", "Funding velocity", "E3", "reversion", "Fast 24h change in funding fades", "-sign(fundingVelZ) if |.|>2", "Hyperliquid funding"),
     pl.when(pl.col("funding_vel_z").abs() > 2).then(-_sign(pl.col("funding_vel_z"))).otherwise(0)),
    (Strand("S15", "Liquidity magnet", "E5", "flow", "Nearer estimated liquidation cluster pulls price", "+1 if up-cluster < 3 ATR and < half the down distance", "OHLCV (ESTIMATED_LIQUIDITY_ZONE)"),
     _vote((pl.col("liq_dist_up_atr") < 3) & (pl.col("liq_dist_up_atr") < 0.5 * pl.col("liq_dist_dn_atr").fill_null(1e9)),
           (pl.col("liq_dist_dn_atr") < 3) & (pl.col("liq_dist_dn_atr") < 0.5 * pl.col("liq_dist_up_atr").fill_null(1e9)))),
    (Strand("S16", "Cascade exhaustion", "E5", "reversion", "Fade the bar after a range/volume cascade", "-cascade_dir[t-1]", "OHLCV"),
     (-pl.col("cascade_dir").shift(1).fill_null(0)).cast(pl.Int32)),
    (Strand("S17", "Regime direction", "E7", "trend", "Strong-trend regime direction", "+1 STRONG_TREND_BULL, -1 STRONG_TREND_BEAR", "OHLCV"),
     _vote(pl.col("regime") == "STRONG_TREND_BULL", pl.col("regime") == "STRONG_TREND_BEAR")),
    (Strand("S18", "Reference alignment", "E8", "trend", "Reference market trend when 48h correlation exceeds 0.5", "ref_trend if corr48>0.5", "OHLCV of BTC / S&P 500"),
     pl.when(pl.col("corr_ref") > 0.5).then(pl.col("ref_trend").cast(pl.Int32)).otherwise(0)),
    (Strand("S19", "EMA21 pullback", "E1", "trend", "Trend bar that tags EMA21 and closes on the trend side", "+1 stack up & low<=EMA21<=close", "OHLCV"),
     _vote((pl.col("ema21") > pl.col("ema55")) & (l <= pl.col("ema21")) & (c > pl.col("ema21")),
           (pl.col("ema21") < pl.col("ema55")) & (h >= pl.col("ema21")) & (c < pl.col("ema21")))),
    (Strand("S20", "Swing structure", "E5", "trend", "Higher highs and higher lows (or lower/lower)", "+1 HH&HL from confirmed pivots", "OHLCV"),
     _vote((pl.col("swing_high") > pl.col("swing_high_prev")) & (pl.col("swing_low") > pl.col("swing_low_prev")),
           (pl.col("swing_high") < pl.col("swing_high_prev")) & (pl.col("swing_low") < pl.col("swing_low_prev")))),
    (Strand("S21", "VWAP reversion", "E2", "reversion", "Price more than 2 ATR from the 24-bar VWAP fades", "-sign(dev) if |dev|>2 ATR", "OHLCV"),
     pl.when(pl.col("vwap_dev_atr").abs() > 2).then(-_sign(pl.col("vwap_dev_atr"))).otherwise(0)),
    (Strand("S22", "Inside-bar break", "E1", "trend", "Close beyond the range of a prior inside bar", "+1 prev inside & close>high[t-1]", "OHLCV"),
     _vote(pl.col("prev_inside") & (c > h.shift(1)), pl.col("prev_inside") & (c < l.shift(1)))),
    (Strand("S23", "Prior-day sweep", "E5", "reversion", "Trade through the prior 24-bar extreme then close back inside", "+1 low<pdLow & close>pdLow", "OHLCV"),
     _vote((l < pl.col("pd_low")) & (c > pl.col("pd_low")), (h > pl.col("pd_high")) & (c < pl.col("pd_high")))),
    (Strand("S24", "Strong close", "E2", "flow", "Wide bar closing in its outer 15%", "+1 CLV>0.7 & range>ATR", "OHLCV"),
     _vote((pl.col("clv") > 0.7) & (pl.col("range_atr") > 1), (pl.col("clv") < -0.7) & (pl.col("range_atr") > 1))),
    (Strand("S25", "Keltner ride", "E6", "trend", "Close outside the 1.5 ATR Keltner channel", "+1 close>KCupper", "OHLCV"),
     _vote(c > pl.col("kc_upper"), c < pl.col("kc_lower"))),
    (Strand("S26", "Time-series momentum", "E1", "trend", "Sign of the 7-day return", "sign(ln(close/close[t-168]))", "OHLCV"),
     _sign(pl.col("roc168"))),
]

LIVE_ONLY: list[Strand] = [
    Strand("S27", "Book imbalance", "E2", "flow", "Top-10 depth imbalance beyond 0.25", "sign((bid-ask)/(bid+ask)) if |.|>0.25", "Hyperliquid L2 (live only)", False),
    Strand("S28", "Microprice skew", "E2", "flow", "Microprice away from mid by more than 0.5 bp", "sign(microprice-mid)", "Hyperliquid L2 (live only)", False),
    Strand("S29", "OI quadrant", "E4", "flow", "Price/open-interest quadrant over the last hour", "+1 LONG_BUILDUP/SHORT_COVERING, -1 SHORT_BUILDUP/LONG_UNWIND", "Hyperliquid OI snapshots (live only)", False),
    Strand("S30", "Spread anomaly", "E9", "context", "Spread above 5x its median (non-directional)", "flag", "Hyperliquid L2 (live only)", False),
]

STRAND_IDS = [s.id for s, _ in STRANDS]
STRAND_COLS = [f"s_{s.id.lower()}" for s, _ in STRANDS]


def registry() -> list[dict]:
    return [s.as_dict() for s, _ in STRANDS] + [s.as_dict() for s in LIVE_ONLY]


def add_strands(frame: pl.DataFrame) -> pl.DataFrame:
    if frame.height == 0:
        return frame
    return frame.with_columns([expr.fill_null(0).cast(pl.Int8).alias(col) for (s, expr), col in zip(STRANDS, STRAND_COLS)])


def contradiction_expr(direction: pl.Expr) -> pl.Expr:
    """Share of non-zero validated strands voting against `direction`."""
    agree = pl.sum_horizontal([(pl.col(cname) == direction).cast(pl.Int32) for cname in STRAND_COLS])
    oppose = pl.sum_horizontal([(pl.col(cname) == -direction).cast(pl.Int32) for cname in STRAND_COLS])
    return pl.when(agree + oppose > 0).then(oppose / (agree + oppose)).otherwise(0.0)


def live_strand_votes(of: dict, spread_median_bps: float | None) -> dict[str, int]:
    votes = {"S27": 0, "S28": 0, "S29": 0, "S30": 0}
    if of.get("l2_imbalance") is not None and abs(of["l2_imbalance"]) > 0.25:
        votes["S27"] = 1 if of["l2_imbalance"] > 0 else -1
    if of.get("microprice_skew_bps") is not None and abs(of["microprice_skew_bps"]) > 0.5:
        votes["S28"] = 1 if of["microprice_skew_bps"] > 0 else -1
    q = of.get("oi_quadrant")
    votes["S29"] = 1 if q in ("LONG_BUILDUP", "SHORT_COVERING") else -1 if q in ("SHORT_BUILDUP", "LONG_UNWIND") else 0
    if spread_median_bps and of.get("spread_bps") and of["spread_bps"] > 5 * spread_median_bps:
        votes["S30"] = 1
    return votes
