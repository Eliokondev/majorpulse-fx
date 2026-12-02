"""Central configuration for Strand Desk AI.

Every tunable that affects validation results lives here so the audit report can
record exactly which settings produced a given set of numbers.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
load_dotenv(ROOT / ".env")

STORAGE_DIR = Path(os.environ.get("STRAND_STORAGE_DIR", BACKEND / "storage"))
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
DUCKDB_PATH = Path(os.environ.get("STRAND_DUCKDB_PATH", STORAGE_DIR / "market.duckdb"))
LEDGER_PATH = Path(os.environ.get("STRAND_LEDGER_PATH", STORAGE_DIR / "ledger.sqlite"))
REPORT_PATH = ROOT / "VALIDATION_REPORT.md"
FRONTEND_DIST = ROOT / "frontend" / "dist"

# ---------------------------------------------------------------- universe
CRYPTO = ["BTC", "ETH", "SOL", "LTC", "BNB", "NEAR", "UNI", "DOGE", "HYPE", "XRP", "LINK", "AVAX"]
FOREX = ["EURUSD=X", "GBPUSD=X", "USDJPY=X", "USDCHF=X", "USDCAD=X", "NZDUSD=X", "AUDUSD=X", "GC=F"]
INDICES = ["^NDX", "^GSPC", "^DJI", "^GDAXI", "^FTSE"]

DISPLAY_NAMES = {
    "EURUSD=X": "EUR/USD", "GBPUSD=X": "GBP/USD", "USDJPY=X": "USD/JPY", "USDCHF=X": "USD/CHF",
    "USDCAD=X": "USD/CAD", "NZDUSD=X": "NZD/USD", "AUDUSD=X": "AUD/USD",
    "GC=F": "GOLD (GC=F futures, XAU proxy)",
    "^NDX": "NASDAQ 100", "^GSPC": "S&P 500", "^DJI": "Dow Jones", "^GDAXI": "DAX 40", "^FTSE": "FTSE 100",
}


def asset_class(symbol: str) -> str:
    if symbol in CRYPTO:
        return "crypto"
    if symbol == "GC=F":
        return "metal"
    if symbol in FOREX:
        return "fx"
    if symbol in INDICES:
        return "index"
    raise KeyError(symbol)


def all_symbols() -> list[str]:
    return CRYPTO + FOREX + INDICES


def display_name(symbol: str) -> str:
    return DISPLAY_NAMES.get(symbol, f"{symbol}-PERP")


# ---------------------------------------------------------------- intervals
INTERVAL_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
CRYPTO_INTERVALS = ["15m", "1h", "4h"]
MACRO_INTERVALS = ["1h", "1d"]  # 4h for macro is resampled from 1h, never fetched
DECISION_INTERVAL = "1h"        # every strategy evaluates on closed 1h bars
MIN_BOOTSTRAP_BARS = 1500
HYPERLIQUID_MAX_CANDLES = 5000  # Hyperliquid serves only the most recent 5000 candles per interval
MACRO_1H_PERIOD = "729d"        # Yahoo serves 1h bars for the last 730 days only
MACRO_1D_PERIOD = "5y"

# ---------------------------------------------------------------- costs
# Round-trip fee + slippage as a fraction of price. Crypto uses the directive's 0.06%.
# FX/metal/index use typical retail all-in costs (about 2 pips on EUR/USD, matching the
# 2.2-3.8 pip spreads MajorPulse assumes on its wider universe). Stated in the audit report.
ROUND_TRIP_COST = {"crypto": 0.0006, "fx": 0.0002, "metal": 0.0003, "index": 0.0003}
STRESS_COST_MULTIPLIER = 1.5
STRESS_DELAY_BARS = 1

# ---------------------------------------------------------------- R:R tiers and gates
@dataclass(frozen=True)
class Tier:
    name: str
    reward: float
    wr_low: float
    wr_high: float


TIERS = [
    Tier("1:1", 1.0, 0.65, 0.72),
    Tier("1:1.5", 1.5, 0.60, 0.66),
    Tier("1:2", 2.0, 0.52, 0.60),
]
TIER_BY_NAME = {t.name: t for t in TIERS}


@dataclass(frozen=True)
class Gates:
    min_oos_trades: int = 100           # below this -> EXPERIMENTAL at best
    min_profit_factor: float = 1.25
    min_dsr: float = 0.95               # deflated Sharpe probability
    max_bootstrap_p: float = 0.05       # P(expectancy <= 0) under block bootstrap
    contradiction_max: float = 0.35
    min_half_life_minutes: float = 15.0
    max_signal_correlation: float = 0.75
    bootstrap_iterations: int = 500


GATES = Gates()

# ---------------------------------------------------------------- walk-forward
@dataclass(frozen=True)
class WalkForward:
    n_folds: int = 5
    min_train_fraction: float = 0.4     # first 40% of the timeline is train-only
    embargo_bars: int = 24              # purge gap in decision bars between train labels and test
    calibration_fraction: float = 0.25  # tail of each train window used for isotonic fit
    max_hold_bars: int = 24             # trade expiry in decision bars
    min_train_trades: int = 150


WALK_FORWARD = WalkForward()

LIGHTGBM_PARAMS = dict(
    objective="binary", learning_rate=0.03, n_estimators=300, num_leaves=15, max_depth=4,
    min_child_samples=40, subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
    reg_lambda=1.0, random_state=7, verbose=-1, n_jobs=2,
)

# ---------------------------------------------------------------- runtime
SCAN_INTERVAL_MINUTES = int(os.environ.get("STRAND_SCAN_MINUTES", "5"))
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
ADMIN_TOKEN = os.environ.get("STRAND_ADMIN_TOKEN", "")
HTTP_TIMEOUT = float(os.environ.get("STRAND_HTTP_TIMEOUT", "20"))
NO_TRADE_MESSAGE = "NO QUALIFIED TRADE — MARKET CONDITIONS DO NOT SATISFY REQUIRED EDGE"


@dataclass
class RuntimeFlags:
    kill_switch: bool = False
    disabled_strategies: set[str] = field(default_factory=set)
