/**
 * TypeScript mirror of the backend contract.
 *
 * These types track `backend/app/schemas/*` one-to-one. Regenerate them from
 * the OpenAPI document (`GET /openapi.json`) when the contract changes; the
 * shapes below are the ones the frames consume today.
 */

/* ------------------------------------------------------------------ data -- */

export type ConfidenceFlag = "FRESH" | "STALE" | "CACHED" | "MANUAL" | "DERIVED" | "UNVERIFIED";

export type TtlClass = "hot" | "warm" | "cold";

export type AccessMethod =
  | "http_json"
  | "http_csv"
  | "http_xml"
  | "bulk_zip"
  | "xlsx_static"
  | "ftp_archive"
  | "manual_queue"
  | "paid_reserved";

export type SourceAttemptStatus =
  | "SUCCESS"
  | "NOT_FOUND"
  | "RATE_LIMITED"
  | "MALFORMED"
  | "STALE"
  | "TIMEOUT"
  | "ERROR"
  | "SKIPPED";

export interface Provenance {
  source_id: string;
  category: string;
  retrieval_ts: string;
  as_of_date: string;
  version_hash: string;
  confidence: ConfidenceFlag;
  ttl_class: TtlClass;
  license: string | null;
  redistribute: boolean;
  url: string | null;
  notes: string | null;
}

export interface SourceAttempt {
  run_id: string | null;
  source_id: string;
  category: string;
  status: SourceAttemptStatus;
  latency_ms: number;
  error_code: string | null;
  detail: string | null;
  retrieval_ts: string;
  as_of_date: string | null;
  version_hash: string | null;
  confidence: ConfidenceFlag | null;
  http_status: number | null;
  retries: number;
}

export interface SourceHealth {
  source_id: string;
  category: string | null;
  attempts: number;
  successes: number;
  success_rate: number;
  avg_latency_ms: number | null;
  p95_latency_ms: number | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  last_error: string | null;
  staleness_days: number | null;
}

export interface SourceHealthResponse {
  sources: SourceHealth[];
}

export interface CredentialInfo {
  required: boolean;
  env: string | null;
  header: string | null;
  query: string | null;
  scheme: string | null;
  notes: string | null;
  present: boolean;
}

export interface SourceHealthSummary {
  attempts: number;
  success_rate: number;
  p95_latency_ms: number | null;
  last_success_at: string | null;
  last_error: string | null;
  staleness_days: number | null;
}

export interface SourceSpec {
  health?: SourceHealthSummary;
  id: string;
  category: string;
  access_method: AccessMethod;
  endpoint: string;
  rate_limit: { requests: number; per_seconds: number };
  ttl: { hot: number; warm: number; cold: number };
  ttl_class: TtlClass;
  license: string;
  redistribute: boolean;
  priority: number;
  parser: string | null;
  enabled: boolean;
  credential: CredentialInfo;
  notes: string | null;
}

export interface SourcesResponse {
  registry_version: string;
  categories: string[];
  sources: SourceSpec[];
}

export interface SyncResult {
  source_id: string;
  category: string;
  status: string;
  rows: Record<string, number>;
  total_rows: number;
  latency_ms: number;
  detail: string | null;
  error_code: string | null;
  version_hash: string | null;
  confidence: string;
  cache_key: string | null;
  from_cache: boolean;
}

export interface DataStats {
  tables: Record<string, number>;
  companies: number;
  facts: number;
  reference_rows: number;
  cache_entries: number;
  datasets: number;
  market: { market_inputs: number; macro_series: number };
  schema_version: number;
}

export interface StoredCompany {
  id: string;
  ticker: string | null;
  name: string | null;
  cik: string | null;
  sector: string | null;
  industry: string | null;
  currency: string | null;
  retrieved_at: string | null;
}

export interface DatasetRecord {
  id: string;
  source_id: string;
  dataset: string;
  content_hash: string | null;
  row_count: number | null;
  bytes: number | null;
  storage_path: string | null;
  format: string | null;
  retrieved_at: string | null;
  notes: string | null;
}

/* --------------------------------------------------------------- methods -- */

export type MethodFamily =
  | "income"
  | "market"
  | "cost"
  | "hybrid"
  | "emerging"
  | "digital"
  | "simulation"
  | "unit";

export type ValueBasis = "enterprise" | "equity" | "per_share";

export interface MethodCoverage {
  method: string;
  family: MethodFamily;
  label: string;
  value_basis: ValueBasis;
  implemented: boolean;
  engine_version: string | null;
  required_categories: string[];
}

export interface MethodsResponse {
  methods: MethodCoverage[];
}

/* ------------------------------------------------------------ valuation -- */

export interface ValuationBrief {
  method: string;
  family: MethodFamily;
  value_basis: ValueBasis;
  point: number;
  quantiles: Record<string, number>;
  currency: string;
  applicable: boolean;
  exclusion_reason: string | null;
  data_quality: number;
  applicability: number;
  diagnostics: Record<string, unknown>;
  assumptions: Record<string, unknown>;
  provenance: string[];
  provenance_detail: Provenance[];
}

export interface AssumptionSet {
  id: string | null;
  company_id: string | null;
  wacc: number | null;
  cost_of_equity: number | null;
  erp_vintage: string | null;
  tax_rate: number | null;
  terminal_g: number | null;
  beta: number | null;
  risk_free_rate: number | null;
  seed: number;
  version: number;
  overrides: Record<string, unknown>;
  created_by: string | null;
  created_at: string;
}

export type RunStatus =
  | "PENDING"
  | "RUNNING"
  | "SUCCEEDED"
  | "FAILED"
  | "INSUFFICIENT_DATA";

export interface ValuationRun {
  id: string;
  company_id: string;
  company_name: string | null;
  ticker: string | null;
  as_of: string;
  assumption_set_id: string | null;
  engine_version: string;
  dataset_version: string;
  seed: number;
  status: RunStatus;
  created_by: string;
  created_at: string;
  inputs_hash: string;
  methods: string[];
}

export interface FootballFieldEntry {
  method: string;
  family: string;
  low: number;
  mid: number;
  high: number;
  point: number;
  applicable: boolean;
  exclusion_reason: string | null;
  weight: number;
}

export interface FootballField {
  run_id: string;
  currency: string;
  entries: FootballFieldEntry[];
  consolidated: Record<string, number>;
  per_share: Record<string, number>;
}

export interface EnsembleResult {
  run_id: string | null;
  algorithm: string;
  point: number;
  p10: number;
  p25: number | null;
  p50: number;
  p75: number | null;
  p90: number;
  currency: string;
  weighted_mean: number | null;
  weighted_median: number | null;
  geometric_mean: number | null;
  harmonic_mean: number | null;
  effective_methods: number;
  disagreement: number;
  confidence: number;
  confidence_band: string;
  narrative: string;
  method_weights: Record<string, number>;
  excluded: { method: string; reason: string }[];
  per_share: Record<string, number>;
  diagnostics: Record<string, unknown>;
  briefs: ValuationBrief[];
  status: RunStatus;
}

export interface DerivationStep {
  label: string;
  formula: string;
  substituted: string;
  result: number | null;
  note: string | null;
}

export interface Sensitivity {
  driver: string;
  elasticity: number;
  value_at_base: number;
  value_shocked: number;
  unit: string;
}

export interface EngineDetail {
  method: string;
  derivation: DerivationStep[];
  sensitivities: Sensitivity[];
  diagnostics: Record<string, unknown>;
  warnings: string[];
  engine_version: string | null;
}

export interface Peer {
  ticker: string;
  ev_ebitda?: number;
  ev_sales?: number;
  pe?: number;
  [key: string]: number | string | undefined;
}

export interface ValuationResponse {
  run: ValuationRun;
  briefs: ValuationBrief[];
  ensemble: EnsembleResult | null;
  provenance: Provenance[];
  attempts: SourceAttempt[];
  football_field: FootballField | null;
  details: Record<string, EngineDetail>;
  peers: Peer[];
  acquisition?: AcquisitionReport | null;
  forecast?: Record<string, unknown> | null;
}

export interface ValuationRequest {
  company_id: string;
  as_of: string;
  methods?: string[];
  assumptions?: Partial<AssumptionSet>;
  simulation?: Record<string, unknown>;
  ensemble?: { algorithm: string };
  operator?: string;
}

export interface BacktestResult {
  n_deals: number;
  mape: number;
  pinball_10: number;
  pinball_90: number;
  coverage_80: number;
  sharpness: number;
  skill_vs_best_single: number;
  per_method_mape: Record<string, number>;
  passed: boolean;
  notes: string[];
}

export interface CompanyResolveResponse {
  company_id: string;
  ticker: string | null;
  cik: string | null;
  name: string;
  sector: string | null;
  industry: string | null;
  lifecycle_stage: string | null;
  currency: string;
  securities: Record<string, unknown>[];
  matched_by: string;
}

export interface AuditRecord {
  run_id: string;
  actor: string;
  action: string;
  payload_hash: string;
  ts: string;
  payload: Record<string, unknown>;
}

export interface RunDetail {
  run: ValuationRun;
  audit: AuditRecord[];
}


/* ------------------------------------------------------- data readiness -- */

export type InputState = "FRESH" | "STALE" | "MISSING" | "FAILED" | "SKIPPED";

export interface InputStatus {
  key: string;
  label: string;
  state: InputState;
  source_id: string | null;
  rows: number;
  retrieved_at: string | null;
  age_hours: number | null;
  version_hash: string | null;
  reason: string | null;
  detail: string | null;
  action: string | null;
}

export interface AcquisitionReport {
  ticker: string;
  company_id: string | null;
  company_name: string | null;
  as_of: string;
  resolved_by: string;
  usable: boolean;
  inputs: InputStatus[];
  problems: string[];
}

export interface PeerSetResult {
  ok: boolean;
  reason?: string;
  ticker?: string;
  sic?: string | null;
  sic_description?: string | null;
  peer_count?: number;
  peers?: Peer[];
  discovery?: Record<string, number>;
}

export interface CompanyReadiness {
  ticker: string | null;
  company_id: string;
  company_name: string | null;
  acquisitions: {
    input_key: string;
    status: string;
    source_id: string | null;
    rows: number | null;
    retrieved_at: string | null;
    reason: string | null;
    detail: string | null;
  }[];
  facts: number;
  concepts: string[];
  price: number | null;
}
