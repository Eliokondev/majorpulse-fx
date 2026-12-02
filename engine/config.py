"""MajorPulse FX — static configuration for the 10-pair G10 universe.

Every tunable constant used by the engine lives here so behaviour can be
audited in one place. Values marked "spec" come straight from the build brief.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("MAJORPULSE_DATA_DIR", ROOT / "data"))
CACHE_DIR = Path(os.environ.get("MAJORPULSE_CACHE_DIR", ROOT / ".cache"))

CURRENCIES = ["USD", "EUR", "GBP", "JPY", "CAD", "AUD", "NZD", "CHF"]


@dataclass(frozen=True)
class PairMeta:
    symbol: str            # "EUR/USD"
    base: str
    quote: str
    pip: float             # price units per pip
    spread_pips: float     # realistic retail ECN spread deducted from every trade
    category: str          # "MAJOR" | "CROSS"
    yahoo: str
    dukascopy: str
    strategies: tuple      # primary strategy modules allowed on this pair (spec)
    tokyo_candidate: bool  # may trade 00:30–03:30 UTC if validated >60% OOS
    sl_buffer_a: float = 2.5  # Strategy A stop buffer beyond sweep extreme (pips)

    @property
    def key(self) -> str:
        return self.symbol.replace("/", "")

    @property
    def is_usd(self) -> bool:
        return "USD" in (self.base, self.quote)


PAIRS: dict[str, PairMeta] = {
    p.key: p
    for p in [
        PairMeta("EUR/USD", "EUR", "USD", 0.0001, 0.8, "MAJOR", "EURUSD=X", "EUR-USD", ("A", "B", "C", "D"), False),
        PairMeta("GBP/USD", "GBP", "USD", 0.0001, 0.8, "MAJOR", "GBPUSD=X", "GBP-USD", ("A", "B", "D"), False),
        PairMeta("USD/JPY", "USD", "JPY", 0.01, 0.8, "MAJOR", "USDJPY=X", "USD-JPY", ("A", "B", "D"), True),
        PairMeta("USD/CAD", "USD", "CAD", 0.0001, 1.2, "MAJOR", "USDCAD=X", "USD-CAD", ("C",), False),
        PairMeta("AUD/USD", "AUD", "USD", 0.0001, 1.0, "MAJOR", "AUDUSD=X", "AUD-USD", ("B", "C", "D"), True),
        PairMeta("USD/CHF", "USD", "CHF", 0.0001, 1.2, "MAJOR", "USDCHF=X", "USD-CHF", ("C",), False),
        PairMeta("NZD/USD", "NZD", "USD", 0.0001, 1.4, "MAJOR", "NZDUSD=X", "NZD-USD", ("B", "C", "D"), True),
        PairMeta("EUR/GBP", "EUR", "GBP", 0.0001, 1.2, "CROSS", "EURGBP=X", "EUR-GBP", ("C",), False),
        PairMeta("EUR/JPY", "EUR", "JPY", 0.01, 1.5, "CROSS", "EURJPY=X", "EUR-JPY", ("A", "B", "D"), True),
        PairMeta("GBP/JPY", "GBP", "JPY", 0.01, 1.8, "CROSS", "GBPJPY=X", "GBP-JPY", ("A", "B", "D"), True, 4.0),
    ]
}

DXY_YAHOO = "DX-Y.NYB"
# ICE DXY weights. SEK (4.2%) has no leg in our basket, so the synthetic index omits it.
DXY_WEIGHTS = {"EURUSD": -0.576, "USDJPY": 0.136, "GBPUSD": -0.119, "USDCAD": 0.091, "USDCHF": 0.036}
DXY_CONST = 50.14348112

# Cross routing: (leg_pair, sign). sign=+1 means "leg bullish supports cross bullish".
CROSS_LEGS = {
    "EURGBP": [("EURUSD", +1), ("GBPUSD", -1)],
    "EURJPY": [("EURUSD", +1), ("USDJPY", +1)],
    "GBPJPY": [("GBPUSD", +1), ("USDJPY", +1)],
}

CORRELATION_GROUPS = [("EURUSD", "GBPUSD"), ("AUDUSD", "NZDUSD"), ("EURJPY", "GBPJPY")]

STRATEGY_NAMES = {
    "A": "Liquidity Sweep + MSS",
    "B": "EMA Pullback",
    "C": "Squeeze Mean-Reversion",
    "D": "H1 Trend Pullback",
    "E": "RSI(2) Trend Pullback",
}

# ---- Sessions (UTC, minutes from midnight; end exclusive) -------------------
def _m(h: int, m: int = 0) -> int:
    return h * 60 + m

SESSIONS = {
    "LONDON": (_m(7), _m(10, 30)),
    "NY": (_m(12, 30), _m(16, 30)),
    "TOKYO": (_m(0, 30), _m(3, 30)),
}
ASIAN_RANGE = (_m(0), _m(6))
# Signals not resolved by this UTC time on their entry day are closed at market.
SESSION_EXPIRY = {"TOKYO": _m(9), "LONDON": _m(16, 30), "NY": _m(21)}

# ---- Filters ----------------------------------------------------------------
NEWS_BLOCK_BEFORE_MIN = 30
NEWS_BLOCK_AFTER_MIN = 15
STRENGTH_SPREAD_MIN = 40.0
STRENGTH_EXTREME = 75.0
STRENGTH_SPREAD_SOFT = 15.0     # "bought currency clearly stronger" (soft mode)
STRENGTH_EXTREME_SOFT = 45.0    # soft over-extension for mean reversion
MAX_SIGNALS_PER_CURRENCY = 2

# ---- R:R resolver -----------------------------------------------------------
TP_BARRIER_BUFFER_PIPS = 1.5
# Fractal order for "major" swings used as opposing barriers (bars each side).
SWING_ORDER = {"H1": 3, "H4": 2}
RR_REJECT_BELOW = 0.80          # user decision (Dec 2026): tiers start at 1:0.8 and 1:1.0
RR_TIERS = {  # strategy -> ordered tiers it may use; never above the structural runway
    "A": [0.8, 1.0, 1.2, 1.5, 2.0],
    "B": [0.8, 1.0, 1.3, 1.5, 2.0],
    "C": [0.8, 1.0, 1.2, 1.5],
    "D": [1.3, 1.5, 2.0],          # validated best config: low-runway D setups lose (see README)
    "E": [0.8, 1.0, 1.2, 1.5, 2.0],
}
TIMEFRAME_MINUTES = {"M15": 15, "M30": 30}
BREAKEVEN_TRIGGER_R = 1.0
ADX_TREND_UNLOCK = 25.0

# ---- Validation gates (spec) -------------------------------------------------
@dataclass(frozen=True)
class ValidationConfig:
    history_months: int = 36
    train_months: int = 9
    test_months: int = 3
    step_months: int = 3          # non-overlapping OOS windows
    mc_runs: int = 1000
    mc_dd_limit_pct: float = 8.0
    risk_per_trade_pct: float = 1.0
    min_win_rate: float = 0.60
    min_profit_factor: float = 1.45
    min_oos_trades: int = 30      # below this, the result is statistically meaningless
    min_train_trades: int = 15
    tokyo_min_trades: int = 15


VALIDATION = ValidationConfig()

# ---- Strategy defaults + walk-forward parameter grids -----------------------
STRATEGY_DEFAULTS = {
    "A": dict(mss_lookback=6, mss_window=8, fill_window=8, displacement_atr=0.8, strength_mode="spec"),
    "B": dict(adx_min=25.0, sl_atr=1.5, rsi_lo=40.0, rsi_hi=50.0, pin_ratio=1.5, strength_mode="spec",
              trigger="spec", rsi_window=1),
    "C": dict(adx_max=20.0, bb_dev=2.2, rsi_ob=72.0, rsi_os=28.0, sl_atr=1.2,
              require_divergence=True, require_sr=True, strength_mode="spec"),
    # D: research-derived (Dec 2026). Simpler trend pullback; see README "Strategy D".
    "D": dict(adx_min=25.0, look=4, body=0.5, tol=0.3, h4=True, sl_atr=0.5, route=True),
}
# Spec values are always in the grid; the walk-forward picks per fold on TRAIN data only.
PARAM_GRID = {
    "A": [dict(displacement_atr=d, strength_mode=m) for m in ("spec", "soft", "off") for d in (0.6, 0.8)],
    "B": [dict(strength_mode=m, rsi_window=w, sl_atr=s) for m in ("spec", "soft") for w in (1, 4) for s in (1.0, 1.5)],
    "C": [dict(require_divergence=dv, require_sr=sr, sl_atr=s) for dv in (True, False) for sr in (True, False)
          for s in (1.2, 0.6)],
    "D": [dict(body=b, h4=h, sl_atr=s) for b in (0.5, 0.6) for h in (True, False) for s in (0.2, 0.5)],
}

TIMEFRAMES = {"M15": "15min", "H1": "1h", "H4": "4h"}


@dataclass
class Paths:
    signals: Path = field(default_factory=lambda: DATA_DIR / "signals.json")
    validation: Path = field(default_factory=lambda: DATA_DIR / "validation_metrics.json")
    strength: Path = field(default_factory=lambda: DATA_DIR / "currency_strength.json")
    ledger: Path = field(default_factory=lambda: DATA_DIR / "paper_ledger.json")
    news: Path = field(default_factory=lambda: DATA_DIR / "news.json")
    status: Path = field(default_factory=lambda: DATA_DIR / "status.json")
    candles_dir: Path = field(default_factory=lambda: DATA_DIR / "candles")


PATHS = Paths()


def pips(pair: str, price_distance: float) -> float:
    return price_distance / PAIRS[pair].pip
