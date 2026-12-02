"""Pydantic v2 response models. frontend/src/types/api.ts mirrors these one to one."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

FeedState = Literal["FRESH", "STALE_FEED", "MARKET_CLOSED"]
StrategyState = Literal["PRODUCTION", "EXPERIMENTAL", "RETIRED", "UNVALIDATED"]
Verdict = Literal["QUALIFIED", "SHADOW", "REJECTED"]
SignalState = Literal["ACTIVE", "TP_HIT", "SL_HIT", "EXPIRED"]


class FeedStatus(BaseModel):
    symbol: str
    interval: str
    status: FeedState
    age_open_seconds: Optional[float] = None
    limit_seconds: Optional[float] = None
    market_open: bool
    last_close_ts: Optional[int] = None


class JobStatus(BaseModel):
    id: str
    next_run: Optional[str] = None
    last_run: Optional[str] = None
    last_duration_s: Optional[float] = None
    last_error: Optional[str] = None
    runs: int = 0


class HealthResponse(BaseModel):
    ok: bool
    server_time: str
    started_at: str
    kill_switch: bool
    disabled_strategies: list[str]
    models_loaded: list[str]
    audit_run_id: Optional[str] = None
    audit_generated_at: Optional[str] = None
    ledger_length: int
    ledger_head: Optional[str] = None
    scheduler_running: bool
    jobs: list[JobStatus]
    feeds: list[FeedStatus]
    production_strategies: int
    message: str


class StrandVote(BaseModel):
    id: str
    name: str
    vote: int
    validated: bool


class DecisionStage(BaseModel):
    stage: str
    passed: bool
    value: Optional[float | str] = None
    limit: str
    detail: str = ""


class CandidateDecision(BaseModel):
    family: str
    family_name: str
    tier: str
    direction: Literal["LONG", "SHORT"]
    verdict: Verdict
    strategy_status: StrategyState
    probability: Optional[float] = None
    expectancy_r: Optional[float] = None
    entry: float
    stop: float
    target: float
    stages: list[DecisionStage]


class ScannerRow(BaseModel):
    symbol: str
    display: str
    asset_class: str
    mode: Literal["CRYPTO_LIVE", "HTF_SESSION_MODE"]
    price: Optional[float] = None
    change_24h_pct: Optional[float] = None
    bar_ts: Optional[int] = None
    feed: FeedStatus
    regime: Optional[str] = None
    engines: dict[str, dict[str, Optional[float | str | bool]]]
    strands: list[StrandVote]
    routed_families: list[str]
    candidates: list[CandidateDecision]


class ScannerResponse(BaseModel):
    generated_at: Optional[str] = None
    scan_duration_s: Optional[float] = None
    rows: list[ScannerRow]


class Signal(BaseModel):
    id: str
    symbol: str
    display: str
    asset_class: str
    family: str
    family_name: str
    tier: str
    reward: float
    direction: Literal["LONG", "SHORT"]
    verdict: Literal["QUALIFIED", "SHADOW"]
    strategy_status: StrategyState
    entry: float
    stop: float
    target: float
    probability: Optional[float] = None
    calibrated_wr: Optional[float] = None
    expectancy_r: Optional[float] = None
    cost_r: float
    regime: Optional[str] = None
    contradiction: float
    signal_bar_ts: int
    created_ts: int
    expires_ts: int
    state: SignalState
    exit_price: Optional[float] = None
    exit_ts: Optional[int] = None
    realized_r: Optional[float] = None
    opened_hash: Optional[str] = None
    resolved_hash: Optional[str] = None
    stages: list[DecisionStage] = Field(default_factory=list)


class ActiveSignalsResponse(BaseModel):
    qualified: list[Signal]
    shadow: list[Signal]
    message: Optional[str] = None


class SignalHistoryResponse(BaseModel):
    signals: list[Signal]
    total: int


class StrategyStatusOut(BaseModel):
    family: str
    family_name: str
    tier: str
    status: StrategyState
    n: int
    win_rate: Optional[float] = None
    calibrated_wr: Optional[float] = None
    calibrated_ci: Optional[list[float]] = None
    profit_factor: Optional[float] = None
    expectancy_r: Optional[float] = None
    max_drawdown_r: Optional[float] = None
    mc_dd_p95: Optional[float] = None
    dsr: Optional[float] = None
    bootstrap_p: Optional[float] = None
    delayed_expectancy_r: Optional[float] = None
    half_life_minutes: Optional[float] = None
    live_threshold: Optional[float] = None
    failed_gates: list[str]
    enabled: bool


class TierSummary(BaseModel):
    tier: str
    reward: float
    target_wr_low: float
    target_wr_high: float
    n: int
    win_rate: Optional[float] = None
    calibrated_wr: Optional[float] = None
    calibrated_ci: Optional[list[float]] = None
    profit_factor: Optional[float] = None
    expectancy_r: Optional[float] = None
    max_drawdown_r: Optional[float] = None
    mc_dd_p95: Optional[float] = None
    brier: Optional[float] = None
    base_brier: Optional[float] = None
    baseline_n: int = 0
    baseline_expectancy_r: Optional[float] = None


class ReliabilityBin(BaseModel):
    tier: str
    bin_low: float
    bin_high: float
    n: int
    mean_predicted: float
    observed: float


class ConePoint(BaseModel):
    trade: int
    p05: float
    p50: float
    p95: float


class EquityPoint(BaseModel):
    ts: int
    cum_r: float


class LivePerformance(BaseModel):
    tier: str
    verdict: Literal["QUALIFIED", "SHADOW"]
    resolved: int
    wins: int
    win_rate: Optional[float] = None
    total_r: float
    expectancy_r: Optional[float] = None
    active: int


class PerformanceResponse(BaseModel):
    audit_run_id: Optional[str] = None
    audit_generated_at: Optional[str] = None
    data_window: Optional[str] = None
    tiers: list[TierSummary]
    strategies: list[StrategyStatusOut]
    reliability: list[ReliabilityBin]
    cones: dict[str, list[ConePoint]]
    equity: dict[str, list[EquityPoint]]
    live: list[LivePerformance]


class StrandInfo(BaseModel):
    id: str
    name: str
    engine: str
    kind: str
    description: str
    formula: str
    data: str
    validated: bool
    long_votes: int = 0
    short_votes: int = 0


class FamilyInfo(BaseModel):
    code: str
    name: str
    description: str
    regimes: list[str]
    crypto_only: bool


class ResearchResponse(BaseModel):
    strands: list[StrandInfo]
    families: list[FamilyInfo]
    strategies: list[StrategyStatusOut]


class Briefing(BaseModel):
    seq: int
    ts: int
    date: str
    headline: str
    sections: dict[str, list[str]]
    record_hash: str


class BriefingsResponse(BaseModel):
    briefings: list[Briefing]


class AdminActionRequest(BaseModel):
    action: Literal["kill_switch_on", "kill_switch_off", "disable_strategy", "enable_strategy", "scan_now", "briefing_now"]
    family: Optional[str] = None


class AdminActionResponse(BaseModel):
    ok: bool
    action: str
    detail: str
    ledger_seq: Optional[int] = None


class LedgerVerifyResponse(BaseModel):
    ok: bool
    length: int
    first_bad_seq: Optional[int] = None
    problem: Optional[str] = None
    head_hash: str
    checked_ms: int


class LedgerRecord(BaseModel):
    seq: int
    ts: int
    kind: str
    ref: Optional[str] = None
    payload: dict
    prev_hash: str
    record_hash: str


class LedgerRecordsResponse(BaseModel):
    records: list[LedgerRecord]
    total: int


class Candle(BaseModel):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class CandlesResponse(BaseModel):
    symbol: str
    interval: str
    candles: list[Candle]
