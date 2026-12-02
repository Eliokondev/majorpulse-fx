// Exact mirror of backend/api/schemas.py. Keep the two files in step.

export type FeedState = "FRESH" | "STALE_FEED" | "MARKET_CLOSED";
export type StrategyState = "PRODUCTION" | "EXPERIMENTAL" | "RETIRED" | "UNVALIDATED";
export type Verdict = "QUALIFIED" | "SHADOW" | "REJECTED";
export type SignalState = "ACTIVE" | "TP_HIT" | "SL_HIT" | "EXPIRED";
export type Direction = "LONG" | "SHORT";

export interface FeedStatus {
  symbol: string;
  interval: string;
  status: FeedState;
  age_open_seconds: number | null;
  limit_seconds: number | null;
  market_open: boolean;
  last_close_ts: number | null;
}

export interface JobStatus {
  id: string;
  next_run: string | null;
  last_run: string | null;
  last_duration_s: number | null;
  last_error: string | null;
  runs: number;
}

export interface HealthResponse {
  ok: boolean;
  server_time: string;
  started_at: string;
  kill_switch: boolean;
  disabled_strategies: string[];
  models_loaded: string[];
  audit_run_id: string | null;
  audit_generated_at: string | null;
  ledger_length: number;
  ledger_head: string | null;
  scheduler_running: boolean;
  jobs: JobStatus[];
  feeds: FeedStatus[];
  production_strategies: number;
  message: string;
}

export interface StrandVote {
  id: string;
  name: string;
  vote: number;
  validated: boolean;
}

export interface DecisionStage {
  stage: string;
  passed: boolean;
  value: number | string | null;
  limit: string;
  detail: string;
}

export interface CandidateDecision {
  family: string;
  family_name: string;
  tier: string;
  direction: Direction;
  verdict: Verdict;
  strategy_status: StrategyState;
  probability: number | null;
  expectancy_r: number | null;
  entry: number;
  stop: number;
  target: number;
  stages: DecisionStage[];
}

export type EngineValue = number | string | boolean | null;

export interface ScannerRow {
  symbol: string;
  display: string;
  asset_class: string;
  mode: "CRYPTO_LIVE" | "HTF_SESSION_MODE";
  price: number | null;
  change_24h_pct: number | null;
  bar_ts: number | null;
  feed: FeedStatus;
  regime: string | null;
  engines: Record<string, Record<string, EngineValue>>;
  strands: StrandVote[];
  routed_families: string[];
  candidates: CandidateDecision[];
}

export interface ScannerResponse {
  generated_at: string | null;
  scan_duration_s: number | null;
  rows: ScannerRow[];
}

export interface Signal {
  id: string;
  symbol: string;
  display: string;
  asset_class: string;
  family: string;
  family_name: string;
  tier: string;
  reward: number;
  direction: Direction;
  verdict: "QUALIFIED" | "SHADOW";
  strategy_status: StrategyState;
  entry: number;
  stop: number;
  target: number;
  probability: number | null;
  calibrated_wr: number | null;
  expectancy_r: number | null;
  cost_r: number;
  regime: string | null;
  contradiction: number;
  signal_bar_ts: number;
  created_ts: number;
  expires_ts: number;
  state: SignalState;
  exit_price: number | null;
  exit_ts: number | null;
  realized_r: number | null;
  opened_hash: string | null;
  resolved_hash: string | null;
  stages: DecisionStage[];
}

export interface ActiveSignalsResponse {
  qualified: Signal[];
  shadow: Signal[];
  message: string | null;
}

export interface SignalHistoryResponse {
  signals: Signal[];
  total: number;
}

export interface StrategyStatusOut {
  family: string;
  family_name: string;
  tier: string;
  status: StrategyState;
  n: number;
  win_rate: number | null;
  calibrated_wr: number | null;
  calibrated_ci: number[] | null;
  profit_factor: number | null;
  expectancy_r: number | null;
  max_drawdown_r: number | null;
  mc_dd_p95: number | null;
  dsr: number | null;
  bootstrap_p: number | null;
  delayed_expectancy_r: number | null;
  half_life_minutes: number | null;
  live_threshold: number | null;
  failed_gates: string[];
  enabled: boolean;
}

export interface TierSummary {
  tier: string;
  reward: number;
  target_wr_low: number;
  target_wr_high: number;
  n: number;
  win_rate: number | null;
  calibrated_wr: number | null;
  calibrated_ci: number[] | null;
  profit_factor: number | null;
  expectancy_r: number | null;
  max_drawdown_r: number | null;
  mc_dd_p95: number | null;
  brier: number | null;
  base_brier: number | null;
  baseline_n: number;
  baseline_expectancy_r: number | null;
}

export interface ReliabilityBin {
  tier: string;
  bin_low: number;
  bin_high: number;
  n: number;
  mean_predicted: number;
  observed: number;
}

export interface ConePoint {
  trade: number;
  p05: number;
  p50: number;
  p95: number;
}

export interface EquityPoint {
  ts: number;
  cum_r: number;
}

export interface LivePerformance {
  tier: string;
  verdict: "QUALIFIED" | "SHADOW";
  resolved: number;
  wins: number;
  win_rate: number | null;
  total_r: number;
  expectancy_r: number | null;
  active: number;
}

export interface PerformanceResponse {
  audit_run_id: string | null;
  audit_generated_at: string | null;
  data_window: string | null;
  tiers: TierSummary[];
  strategies: StrategyStatusOut[];
  reliability: ReliabilityBin[];
  cones: Record<string, ConePoint[]>;
  equity: Record<string, EquityPoint[]>;
  live: LivePerformance[];
}

export interface StrandInfo {
  id: string;
  name: string;
  engine: string;
  kind: string;
  description: string;
  formula: string;
  data: string;
  validated: boolean;
  long_votes: number;
  short_votes: number;
}

export interface FamilyInfo {
  code: string;
  name: string;
  description: string;
  regimes: string[];
  crypto_only: boolean;
}

export interface ResearchResponse {
  strands: StrandInfo[];
  families: FamilyInfo[];
  strategies: StrategyStatusOut[];
}

export interface Briefing {
  seq: number;
  ts: number;
  date: string;
  headline: string;
  sections: Record<string, string[]>;
  record_hash: string;
}

export interface BriefingsResponse {
  briefings: Briefing[];
}

export type AdminAction =
  | "kill_switch_on"
  | "kill_switch_off"
  | "disable_strategy"
  | "enable_strategy"
  | "scan_now"
  | "briefing_now";

export interface AdminActionRequest {
  action: AdminAction;
  family?: string | null;
}

export interface AdminActionResponse {
  ok: boolean;
  action: string;
  detail: string;
  ledger_seq: number | null;
}

export interface LedgerVerifyResponse {
  ok: boolean;
  length: number;
  first_bad_seq: number | null;
  problem: string | null;
  head_hash: string;
  checked_ms: number;
}

export interface LedgerRecord {
  seq: number;
  ts: number;
  kind: string;
  ref: string | null;
  payload: Record<string, unknown>;
  prev_hash: string;
  record_hash: string;
}

export interface LedgerRecordsResponse {
  records: LedgerRecord[];
  total: number;
}

export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface CandlesResponse {
  symbol: string;
  interval: string;
  candles: Candle[];
}

export interface StreamEvent {
  event: "hello" | "heartbeat" | "scan" | "signal" | "resolution" | "briefing" | "admin";
  data: Record<string, unknown>;
}
