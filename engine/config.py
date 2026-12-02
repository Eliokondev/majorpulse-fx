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
    tradeable: bool = True    # False = strength-matrix input only (never signals)
    g10: bool = False         # one of the 10 G10 pairs the owner requires coverage on

    @property
    def key(self) -> str:
        return self.symbol.replace("/", "")

    @property
    def is_usd(self) -> bool:
        return "USD" in (self.base, self.quote)


# Spec v2 (Dec 2026): round-trip spread/slippage per pair; H1 strategy routing S1/S2/S3.
# "D" (H1 Trend Pullback on M15) stays on the trend pairs; it is the module that passed v1 validation.
PAIRS: dict[str, PairMeta] = {
    p.key: p
    for p in [
        PairMeta("EUR/USD", "EUR", "USD", 0.0001, 1.5, "MAJOR", "EURUSD=X", "EUR-USD", ("S1_BREAKOUT", "S2_SWEEP", "D"), False),
        PairMeta("GBP/USD", "GBP", "USD", 0.0001, 1.6, "MAJOR", "GBPUSD=X", "GBP-USD", ("S1_BREAKOUT", "S2_SWEEP", "D"), False),
        PairMeta("USD/JPY", "USD", "JPY", 0.01, 1.5, "MAJOR", "USDJPY=X", "USD-JPY", ("S1_BREAKOUT", "S3_REVERSION", "D"), True),
        PairMeta("USD/CAD", "USD", "CAD", 0.0001, 1.8, "MAJOR", "USDCAD=X", "USD-CAD", ("S3_REVERSION", "S2_SWEEP"), False),
        PairMeta("AUD/USD", "AUD", "USD", 0.0001, 1.6, "MAJOR", "AUDUSD=X", "AUD-USD", ("S2_SWEEP", "S3_REVERSION", "D"), True),
        PairMeta("USD/CHF", "USD", "CHF", 0.0001, 1.8, "MAJOR", "USDCHF=X", "USD-CHF", ("S3_REVERSION", "S1_BREAKOUT"), False),
        PairMeta("NZD/USD", "NZD", "USD", 0.0001, 1.9, "MAJOR", "NZDUSD=X", "NZD-USD", ("S2_SWEEP", "S1_BREAKOUT", "D"), True),
        PairMeta("EUR/GBP", "EUR", "GBP", 0.0001, 2.0, "CROSS", "EURGBP=X", "EUR-GBP", ("S3_REVERSION", "S2_SWEEP"), False),
        PairMeta("EUR/JPY", "EUR", "JPY", 0.01, 2.1, "CROSS", "EURJPY=X", "EUR-JPY", ("S1_BREAKOUT", "S2_SWEEP", "D"), True),
        PairMeta("GBP/JPY", "GBP", "JPY", 0.01, 2.5, "CROSS", "GBPJPY=X", "GBP-JPY", ("S1_BREAKOUT", "S2_SWEEP", "D"), True, 4.0),
    ]
}
G10_KEYS = tuple(PAIRS)
PAIRS = {k: PairMeta(**{**m.__dict__, "g10": True}) for k, m in PAIRS.items()}


def _x(sym: str, spread: float, tradeable: bool = True) -> PairMeta:
    b, q = sym.split("/")
    return PairMeta(sym, b, q, 0.01 if q == "JPY" else 0.0001, spread, "CROSS", f"{b}{q}=X", f"{b}-{q}",
                    (), False, tradeable=tradeable)


# Spec v3 (Dec 2026): 12 liquid crosses added to strengthen pooled evidence, plus 6 crosses used only
# to complete the 28-pair strength matrix. Round-trip spreads are retail standard-account levels.
for _m in [_x("AUD/JPY", 2.2), _x("CAD/JPY", 2.6), _x("CHF/JPY", 3.0), _x("NZD/JPY", 2.8),
           _x("EUR/AUD", 2.8), _x("EUR/CAD", 2.8), _x("EUR/CHF", 2.2), _x("GBP/AUD", 3.5),
           _x("GBP/CAD", 3.8), _x("GBP/CHF", 3.5), _x("AUD/NZD", 3.0), _x("AUD/CAD", 2.6),
           _x("AUD/CHF", 2.4, False), _x("CAD/CHF", 2.8, False), _x("NZD/CAD", 3.2, False),
           _x("NZD/CHF", 3.2, False), _x("EUR/NZD", 3.6, False), _x("GBP/NZD", 4.5, False)]:
    PAIRS[_m.key] = _m

TRADEABLE = tuple(k for k, m in PAIRS.items() if m.tradeable)

DXY_YAHOO = "DX-Y.NYB"
# ICE DXY weights. SEK (4.2%) has no leg in our basket, so the synthetic index omits it.
DXY_WEIGHTS = {"EURUSD": -0.576, "USDJPY": 0.136, "GBPUSD": -0.119, "USDCAD": 0.091, "USDCHF": 0.036}
DXY_CONST = 50.14348112

# Cross routing: (leg_pair, sign). sign=+1 means "leg bullish supports cross bullish".
_USD_MAJOR = {"EUR": ("EURUSD", +1), "GBP": ("GBPUSD", +1), "AUD": ("AUDUSD", +1), "NZD": ("NZDUSD", +1),
              "JPY": ("USDJPY", -1), "CAD": ("USDCAD", -1), "CHF": ("USDCHF", -1)}
# X/Y cross = (X/USD) x (USD/Y). A leg with sign +1 supports the cross when the leg is bullish.
CROSS_LEGS = {k: [(_USD_MAJOR[m.base][0], _USD_MAJOR[m.base][1]), (_USD_MAJOR[m.quote][0], -_USD_MAJOR[m.quote][1])]
              for k, m in PAIRS.items() if not m.is_usd}

# Pairs that move together; a second open trade inside one group is sized 0.5R.
CORRELATION_GROUPS = [("EURUSD", "GBPUSD"), ("AUDUSD", "NZDUSD"),
                      ("EURJPY", "GBPJPY", "AUDJPY", "CADJPY", "CHFJPY", "NZDJPY"),
                      ("USDCHF", "EURCHF", "GBPCHF"), ("EURAUD", "GBPAUD"), ("EURCAD", "GBPCAD"),
                      ("AUDNZD", "AUDCAD")]

STRATEGY_NAMES = {
    "A": "Liquidity Sweep + MSS",
    "B": "EMA Pullback",
    "C": "Squeeze Mean-Reversion",
    "D": "H1 Trend Pullback",
    "E": "RSI(2) Trend Pullback",
    "S1_BREAKOUT": "H1 Session Breakout & Pullback",
    "S2_SWEEP": "H4/H1 Liquidity Sweep Reversal",
    "S3_REVERSION": "Bollinger Range Reversion",
    # Spec v3 (research round 3, pre-registered)
    "T1": "Daily Trend + H1 Pullback",
    "T2": "Daily Trend + H1 Pullback (1:1.3 min)",
    "T3": "Daily Trend + H1 Pullback (vol band)",
    "T4": "60d Momentum + H1 Pullback",
    "F1": "London 4pm Fix Reversal",
    "F2": "Month-end Fix Reversal",
    "F3": "London 4pm Fix Reversal (large move)",
    "SE1": "Europe-hours Seasonality",
    "SE2": "Americas-hours Seasonality",
    "CRT1": "CRT H4", "CRT2": "CRT D1", "CRT3": "CRT H1",
    "CRT4": "CRT H4 (deep sweep, rejection half)", "CRT5": "CRT H4 + M15 confirmation",
}

# ---- Spec v2: H1 strategy parameters -----------------------------------------
H1_STRATEGIES = ("S1_BREAKOUT", "S2_SWEEP", "S3_REVERSION")
H1_ACTIVE_CLOSE_HOURS = (7, 17)       # evaluate H1 candles that CLOSE between 07:00 and 17:00 UTC
H1_MIN_STOP_PIPS = 6.0
H1_RUNWAY_FRACTION = 0.92             # target = 92% of the structural runway (front-run buffer)
H1_BE_MIN_TARGET = 1.5                # trades targeting >= 1.5R move SL to BE (+0.5 pip) at +1R
H1_BE_OFFSET_PIPS = 0.5
H1_MAX_HOLD_HOURS = 72                # not in spec: unresolved trades close at market after 3 days
H1_RR = {"S1_BREAKOUT": (1.2, 2.0), "S2_SWEEP": (1.0, 1.8), "S3_REVERSION": (1.0, 1.5)}
H1_PARAMS = {
    "S1_BREAKOUT": dict(strength_diff=25.0, sl_atr=1.3, swing_bars=120),
    "S2_SWEEP": dict(wick=0.40, rsi_sell=64.0, rsi_buy=36.0, sl_atr=1.0, swing_bars=48),
    "S3_REVERSION": dict(adx_max=23.0, rsi_buy=42.0, rsi_sell=58.0, sl_atr=1.2, bb_dev=2.0),
}


@dataclass(frozen=True)
class H1ValidationConfig:
    days: int = 730
    is_fraction: float = 0.70
    min_oos_trades: int = 15
    min_decided_win_rate: float = 0.60
    min_profit_factor: float = 1.35
    mc_dd_limit_pct: float = 8.5


H1_VALIDATION = H1ValidationConfig()

# ---- Spec v3: pooled-evidence quarantine (research round 3, see research/PREREGISTRATION.md) ----------
# Pre-registered rule: an existing module whose rules, applied unchanged to all 22 tradeable pairs over
# the 2020-01 → 2025-11 development period, give a pooled profit factor below 1.0 is "proven worse" and is
# quarantined regardless of its single-pair result. Remove an entry only after a new pre-registered test.
POOLED_RESEARCH_FILE = ROOT / "research" / "results" / "dev_results.json"
POOLED_QUARANTINE = {
    "D": "Pooled 22-pair test 2020-01→2025-11: 3,704 trades, decided WR 40.2%, PF 0.75, -0.12R/trade "
         "(EUR/JPY alone: 201 trades, PF 0.95)",
    "S1_BREAKOUT": "Pooled 22-pair test 2020-01→2025-11: 3,136 trades, decided WR 37.6%, PF 0.80, -0.11R/trade",
    "S2_SWEEP": "Pooled 22-pair test 2020-01→2025-11: 1,874 trades, decided WR 35.1%, PF 0.77, -0.13R/trade",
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
TIMEFRAME_MINUTES = {"M15": 15, "M30": 30, "H1": 60}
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


# ---- Owner overrides --------------------------------------------------------------------------------
# Modules the owner chose to publish even though they are BELOW the validation gates. Signals from these
# are shown with an explicit "below gates" label and their true current statistics, and are paper-tracked
# like every other signal. Key "PAIR:STRATEGY" -> note shown on the site.
MANUAL_OVERRIDES = {
    "EURJPY:D": ("Owner override (2 Dec 2026). Below validation gates: last-2y OOS 58.1% WR / PF 1.86 "
                 "(62 trades); 2020-2025 PF 0.95 (201 trades). Not a verified edge."),
}
