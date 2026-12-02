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
        PairMeta("EUR/USD", "EUR", "USD", 0.0001, 0.8, "MAJOR", "EURUSD=X", "EUR-USD", ("A", "B", "C"), False),
        PairMeta("GBP/USD", "GBP", "USD", 0.0001, 0.8, "MAJOR", "GBPUSD=X", "GBP-USD", ("A", "B"), False),
        PairMeta("USD/JPY", "USD", "JPY", 0.01, 0.8, "MAJOR", "USDJPY=X", "USD-JPY", ("A", "B"), True),
        PairMeta("USD/CAD", "USD", "CAD", 0.0001, 1.2, "MAJOR", "USDCAD=X", "USD-CAD", ("C",), False),
        PairMeta("AUD/USD", "AUD", "USD", 0.0001, 1.0, "MAJOR", "AUDUSD=X", "AUD-USD", ("B", "C"), True),
        PairMeta("USD/CHF", "USD", "CHF", 0.0001, 1.2, "MAJOR", "USDCHF=X", "USD-CHF", ("C",), False),
        PairMeta("NZD/USD", "NZD", "USD", 0.0001, 1.4, "MAJOR", "NZDUSD=X", "NZD-USD", ("B", "C"), True),
        PairMeta("EUR/GBP", "EUR", "GBP", 0.0001, 1.2, "CROSS", "EURGBP=X", "EUR-GBP", ("C",), False),
        PairMeta("EUR/JPY", "EUR", "JPY", 0.01, 1.5, "CROSS", "EURJPY=X", "EUR-JPY", ("A", "B"), True),
        PairMeta("GBP/JPY", "GBP", "JPY", 0.01, 1.8, "CROSS", "GBPJPY=X", "GBP-JPY", ("A", "B"), True, 4.0),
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
MAX_SIGNALS_PER_CURRENCY = 2

# ---- R:R resolver -----------------------------------------------------------
TP_BARRIER_BUFFER_PIPS = 1.5
RR_REJECT_BELOW = 1.20
RR_TIERS = {  # strategy -> ordered tiers it may use (spec)
    "A": [1.5, 2.0],
    "B": [1.3, 1.5, 2.0],
    "C": [1.2, 1.5],
}
BREAKEVEN_TRIGGER_R = 1.0
ADX_TREND_UNLOCK = 25.0

# ---- Validation gates (spec) -------------------------------------------------
@dataclass(frozen=True)
class ValidationConfig:
    history_months: int = 18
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
    "A": dict(mss_lookback=6, mss_window=8, fill_window=8, displacement_atr=0.8),
    "B": dict(adx_min=25.0, sl_atr=1.5, rsi_lo=40.0, rsi_hi=50.0, pin_ratio=1.5),
    "C": dict(adx_max=20.0, bb_dev=2.2, rsi_ob=72.0, rsi_os=28.0, sl_atr=1.2,
              require_divergence=True, require_sr=True, require_strength_extreme=True),
}
# Spec values are always in the grid; the walk-forward picks per fold on TRAIN data only.
PARAM_GRID = {
    "A": [dict(displacement_atr=d, mss_lookback=l) for d in (0.6, 0.8, 1.0) for l in (4, 6)],
    "B": [dict(sl_atr=s, adx_min=a) for s in (1.0, 1.5) for a in (25.0, 28.0)],
    "C": [dict(sl_atr=s, bb_dev=b) for s in (0.6, 1.2) for b in (2.0, 2.2)],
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
