/**
 * BE 응답 타입 — be/app/models.py · be/app/routers/*.py · ai/coldshift_ai/contracts.py 와 같은 모양.
 * 필드를 바꿀 때는 docs/contracts.md 와 BE 쪽을 함께 고친다.
 */

export type Role = "terminal" | "investor" | "operator" | "public";

export type CargoClass = "frozen" | "chilled" | "tropical";

export type ScheduleStatus = "recommended" | "approved" | "rejected" | "superseded";

// ── 예측 (S-01) ─────────────────────────────────────────────────────

export interface EtaFactor {
  name: string;
  contribution_h: number;
}

export interface VesselEta {
  vessel_id: string;
  eta: string;
  eta_low: string;
  eta_high: string;
  factors: EtaFactor[];
}

export interface ForecastOutput {
  date: string;
  vessel_eta: VesselEta[];
  load_curve: number[]; // 96칸, kW
  peak_risk: boolean;
  peak_slot: number;
  peak_kw: number;
  model_version: string;
}

export interface VesselBrief {
  vessel_id: string;
  name: string;
  berth: string;
  schedule_eta: string;
  reefer_count: number;
}

export interface ForecastView {
  date: string;
  created_at: string;
  forecast: ForecastOutput;
  vessels: VesselBrief[];
  monthly_peak_kw: number;
  peak_hours: [number, number];
  schedule_id: string | null;
  schedule_status: ScheduleStatus | null;
  assumptions: string[];
}

export interface TrackPoint {
  at: string;
  lat: number;
  lon: number;
}

export interface VesselPosition {
  vessel_id: string;
  name: string;
  berth: string;
  lat: number;
  lon: number;
  speed_kn: number;
  remaining_nm: number;
  schedule_eta: string;
  eta: string;
  eta_low: string;
  eta_high: string;
  reefer_count: number;
  track: TrackPoint[];
  route: TrackPoint[];
}

export interface PositionsView {
  port: { lat: number; lon: number };
  issued_at: string;
  vessels: VesselPosition[];
  source: string;
}

// ── 순서표 (S-02) ───────────────────────────────────────────────────

export interface Tariff {
  effective_from: string;
  band_by_slot: string[];
  energy_won_per_kwh: Record<string, number>;
  demand_won_per_kw: number;
  peak_hours: [number, number];
  assumed: boolean;
  source_note: string;
}

export interface PlugItem {
  reefer_id: string;
  arrival_slot: number;
  plug_slot: number;
  delay_minutes: number;
  precool: boolean;
}

export interface Reason {
  target_id: string;
  action: "delay" | "precool" | "charge_shift" | string;
  constraint: string;
  shifted_kw: number;
  saved_won: number;
}

export interface OptimizeSummary {
  baseline_cost_won: number;
  expected_cost_won: number;
  baseline_peak_kw: number;
  expected_peak_kw: number;
  shifted_kwh: number;
  solver_status: string;
}

export interface OptimizeOutput {
  schedule: PlugItem[];
  charge: { truck_id: string; slot: number }[];
  method: "milp" | "rule";
  expected_curve: number[];
  reasons: Reason[];
  summary: OptimizeSummary;
}

export interface Decision {
  action: "approve" | "modify" | "reject";
  actor: string;
  at: string;
  comment: string | null;
}

export interface ScheduleItem extends PlugItem {
  vessel_id: string;
  cargo_class: CargoClass;
  set_temp_c: number;
  tolerance_c: number;
  sensitive: boolean;
  block: string;
  changed: boolean;
}

export interface ScheduleSummary {
  schedule_id: string;
  version: number;
  status: ScheduleStatus;
  trigger: string;
  created_at: string;
  method: string;
  expected_peak_kw: number;
  expected_cost_won: number;
}

export interface ScheduleView {
  schedule_id: string;
  date: string;
  version: number;
  status: ScheduleStatus;
  trigger: string;
  created_at: string;
  supersedes: string | null;
  decision: Decision | null;
  is_latest: boolean;
  changed_ids: string[];
  baseline_curve: number[];
  output: OptimizeOutput;
  items: ScheduleItem[];
  tariff: Tariff;
  monthly_peak_kw: number;
  fixed_until: number | null;
}

// ── 정산 (S-05 · S-07) ──────────────────────────────────────────────

export interface SavingBreakdown {
  peak_energy_won: number;
  shifted_energy_cost_won: number;
  demand_won: number;
  dr_won: number;
  total_won: number;
}

export interface Allocation {
  gross_won: number;
  opex_won: number;
  operator_won: number;
  investor_won: number;
  investor_share: number;
  opex_ratio: number;
  per_token_won: number;
}

export interface DailyResult {
  date: string;
  baseline_kwh: number;
  actual_kwh: number;
  peak_shifted_kwh: number;
}

export interface SettlementRecord {
  month: string;
  version: number;
  status: "draft" | "confirmed";
  created_at: string;
  confirmed_at: string | null;
  days: number;
  baseline_kwh: number;
  actual_kwh: number;
  baseline_peak_kw: number;
  actual_peak_kw: number;
  peak_shifted_kwh: number;
  saving: SavingBreakdown;
  allocation: Allocation;
  baseline_formula: string;
  baseline_params: Record<string, number | string>;
  baseline_input_hashes: string[];
  /** 일별 기준선 입력 해시의 머클 루트 */
  baseline_merkle_root: string;
  /** 바로 앞에 만든 정산 원본 해시 */
  prev_hash: string | null;
  original_hash: string;
  original_path: string;
  tx_signature: string | null;
  daily: DailyResult[];
  assumptions: string[];
}

export interface RecordView {
  month: string;
  version: number;
  original_hash: string;
  original_url: string;
  /** 일별 기준선 입력 해시 30개의 머클 루트 */
  baseline_merkle_root: string;
  /** 바로 앞에 만든 정산 원본 해시 — 정산끼리 사슬 (첫 정산은 null) */
  prev_hash: string | null;
  tx_signature: string | null;
  explorer_url: string | null;
}

/** GET /records/{month}/proof — 하루치 기준선 입력의 머클 포함 증명 */
export interface MerkleProof {
  month: string;
  version: number;
  date: string;
  leaf: string;
  index: number;
  /** 아래층부터 형제 해시 · 붙는 쪽 */
  proof: { hash: string; side: "left" | "right" }[];
  root: string;
}

/** GET /admin/audit/verify — 감사 기록 해시 사슬 점검 */
export interface AuditVerify {
  ok: boolean;
  count: number;
  broken_at: number | null;
  head: string | null;
}

// ── 투자자 (S-06) ───────────────────────────────────────────────────

export interface Investor {
  wallet: string;
  kyc_verified: boolean;
  kyc_at: string | null;
  frozen: boolean;
  tokens: number;
  invested_this_year_won: number;
}

export interface Product {
  product_id: string;
  name: string;
  mint: string | null;
  facilities: string[];
  token_supply: number;
  token_price_won: number;
  tokens_available: number;
  last_month: string | null;
  last_month_yield_pct: number | null;
  shifted_kwh_total: number;
  contract_url: string | null;
  methodology_url: string | null;
}

export interface SubscriptionResult {
  subscription_id: string;
  wallet: string;
  product_id: string;
  quantity: number;
  amount_won: number;
  status: "allocated" | "rejected";
  reason: string | null;
  at: string;
}

export interface Distribution {
  month: string;
  wallet: string;
  tokens_held: number;
  amount_won: number;
  settlement_version: number;
  original_hash: string;
  tx_signature: string | null;
}

export interface Portfolio {
  wallet: string;
  tokens: number;
  invested_won: number;
  cumulative_distribution_won: number;
  shifted_kwh_share: number;
  frozen: boolean;
}

// ── 관리자 (S-08) ───────────────────────────────────────────────────

export interface TerminalInfo {
  terminal_id: string;
  name: string;
  plug_count: number;
  contract_kw: number;
  monthly_peak_kw: number;
}

export interface AllocationSettings {
  investor_share: number;
  opex_ratio: number;
}

export interface AuditEntry {
  at: string;
  actor: string;
  action: string;
  target: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  /** 직전 줄 해시 · 이 줄 해시 — 해시 사슬 */
  prev_hash: string | null;
  hash: string | null;
}

// ── 실시간 알림 ─────────────────────────────────────────────────────

export interface LiveEvent {
  kind: "peak_risk" | "schedule_recalc" | "schedule_decision" | "settlement_confirmed" | "demo_reset" | string;
  at: string;
  data: Record<string, unknown>;
}
