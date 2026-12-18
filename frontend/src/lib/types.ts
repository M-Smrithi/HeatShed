export type Level = 0 | 1 | 2 | 3
export type LevelName = 'green' | 'yellow' | 'orange' | 'red'

export interface Thresholds { yellow: number; orange: number; red: number }

export interface Reading {
  building_id: string; ts: string
  t_in: number; rh_in: number; t_roof: number; t_globe_est: number
  t_nwb_est: number; wbgt_est: number; t_out: number; provenance: string
}

export interface Building {
  id: string; estate_id: string; name: string; use_type: string
  footprint: { type: 'Polygon'; coordinates: number[][][] }
  centroid_x: number; centroid_y: number
  floor_area_m2: number; width_m: number; depth_m: number; height_m: number
  roof_type: string; roof_label: string; has_insulation: boolean
  ach: number; machine_w_m2: number; workers: number
  workload_class: 'light' | 'moderate' | 'heavy'; acclimatised: boolean; provenance: string
  current: {
    ts: string; reading: Reading | null; level: Level; level_name: LevelName
    thresholds: Thresholds; today_peak_wbgt_est?: number | null; today_peak_t_in?: number | null
  }
}

export interface SimState { start_ts: string; end_ts: string; demo_start_ts: string; cursor_ts: string }

export interface AlertEvent { id: number; alert_id: number; ts: string; type: string; detail: string; building_id?: string }

export interface Alert {
  id: number; building_id: string; status: 'open' | 'closed'
  current_level: Level; max_level: Level; level_name: LevelName; max_level_name: LevelName
  opened_ts: string; last_ts: string; closed_ts: string | null; peak_wbgt_est: number
  trigger: {
    ts: string; level: Level; level_name: LevelName; wbgt_est: number; t_in: number; rh_in: number
    t_globe_est: number; t_out: number; workload_class: string; thresholds: Thresholds
    persistence_readings: number; explanation: string; data_status: string
  }
  acknowledged_level: number; acknowledged_by: string | null; acknowledged_ts: string | null
  escalated: boolean; escalated_ts: string | null; needs_acknowledgement: boolean
  recommended_actions: string[]; actions_note: string | null; events: AlertEvent[]
}

export interface Evidence {
  check: string; value: number | null; unit: string; rule: string; passed: boolean; weight: number; source: string
}
export interface Cause {
  cause: string; label: string; score: number; confidence: 'high' | 'medium' | 'low'
  status: 'likely' | 'possible' | 'unlikely'; evidence: Evidence[]; recommended_inspection: string
}
export interface Diagnosis {
  building_id: string; cursor_ts: string; window_hours: number; data_status: string
  features: Record<string, number | null>; causes: Cause[]; summary: string; missing_information: string[]
}

export interface AlertConfig {
  workload_class: string; reference_wbgt: number; yellow_offset: number; red_offset: number
  persistence_readings: number; clear_margin: number; escalate_after_hours: number
  source_note: string; thresholds: Thresholds
}

export interface WeatherRow { ts: string; t_out: number; rh_out: number; ghi: number; provenance: string }

export type Role = 'admin' | 'manager'
export interface User {
  id: number; email: string; name: string; role: Role; is_active: boolean; is_demo: boolean
  created_at: string; last_login_at: string | null; permissions: string[]; building_ids: string[]
}
export interface AuditEntry {
  id: number; ts: string; sim_ts: string | null; user_id: number | null; user_email: string | null
  action: string; object_type: string | null; object_id: string | null; detail: Record<string, unknown>
}
export interface SystemStatus {
  backend: string; uptime_s: number; app_version: string
  database: { path: string; size_kb: number; schema_version: number; latest_schema_version: number; integrity: string }
  counts: Record<string, number>; users_active: number; open_alerts: number; simulation: SimState
}

// ---------------- Milestone 4 ----------------
export type Severity = 'medium' | 'high' | 'critical'
export type Workflow = 'open' | 'acknowledged' | 'assigned' | 'escalated' | 'resolved' | 'reopened'

export interface AlertEventFull extends AlertEvent { user_email: string | null; reason: string | null }
export interface AlertComment { id: number; alert_id: number; ts: string; sim_ts: string | null; user_id: number; user_name: string; user_email: string; body: string }

export interface AlertFull extends Omit<Alert, 'events' | 'trigger'> {
  workflow: Workflow; severity: Severity; rule: 'wbgt' | 'indoor_temp'; source_class: string; scenario_id: number | null
  assigned_to: number | null; assigned_at: string | null; assignee: { id: number; name: string; email: string } | null
  resolved_by: string | null; resolved_at: string | null; resolution_reason: string | null
  condition_active: boolean; current_severity: Severity | null; building_name: string; building_archived: boolean
  events: AlertEventFull[]; comments: AlertComment[]
  trigger: Alert['trigger'] & { rule: string; value: number; threshold: number; severity: Severity; provenance?: string }
}

export interface Advisory {
  id: number; status: 'open' | 'closed'; level: number; severity: 'low' | 'medium'; opened_ts: string; last_ts: string
  peak_t_out: number; trigger: { explanation: string; value: number; threshold: number; provenance: string }; source_class: string
}

export interface AlertSummary {
  active: number; unresolved: number; needs_acknowledgement: number; escalated: number; resolved: number; total: number
  active_medium: number; active_high: number; active_critical: number; outdoor_advisory: Advisory | null
}

export interface Notification {
  id: number; ts: string; sim_ts: string | null; kind: string; severity: string | null; title: string; body: string | null; link: string | null; read_at: string | null
}

export interface ScenarioDef { id: string; label: string; summary: string; what_to_watch: string }
export interface ScenarioRun {
  id: number; kind: string; label: string; params: Record<string, unknown>; started_by: string; started_at: string
  start_sim_ts: string; end_sim_ts: string; status: string; stopped_at: string | null; provenance?: string
}
export interface ScenarioCompare {
  run_id: number; available: boolean; reason?: string; label?: string; window?: [string, string]; note?: string
  buildings?: { building_id: string; name: string; baseline: CompareCell; scenario: CompareCell }[]
  hourly?: { ts: string; baseline_wbgt_mean: number | null; scenario_wbgt_mean: number | null; baseline_t_out: number | null; scenario_t_out: number | null }[]
}
export interface CompareCell { peak_wbgt: number | null; peak_t_in: number | null; hours_high_or_worse: number; hours_critical: number }

export interface SatObservation {
  id: number; file_name: string; sha256: string; satellite: string | null; acquisition_date: string | null; product_id: string | null
  scene_cloud_cover: number | null; processing_note: string | null; crs: string; width: number; height: number; res_m: number
  bounds_latlon: [[number, number], [number, number]]; image_bounds_latlon: [[number, number], [number, number]]
  valid_pixels: number; total_pixels: number
  stats: { min_c: number; max_c: number; mean_c: number; median_c: number; std_c: number } | null
  campus: { available: boolean; pixels_touching?: number; valid_pixels_touching?: number; area_weighted_mean_c?: number; boundary?: string }
  usable_for_campus: boolean; status: string; issues: string[]; source: string; ingested_at: string
  data_class: string; legend: { min_c: number; max_c: number; stops: string[] }; caveats: string[]
}
export interface SatPixel {
  inside: boolean; value_c: number | null; reason: string | null; row?: number; col?: number
  pixel_centre?: [number, number]; pixel_size_m?: number; acquisition_date?: string; data_class?: string
}

export interface AdminBuildingFull {
  id: string; name: string; use_type: string; estate_id: string; footprint: Building['footprint']
  centroid_x: number; centroid_y: number; x: number; y: number
  floor_area_m2: number; width_m: number; depth_m: number; height_m: number
  retrofits?: string[]
  roof_type: string; roof_label: string; has_insulation: boolean; roof_properties: { absorptance: number; emissivity: number; u_in: number }
  ach: number; machine_w_m2: number; workers: number; workload_class: 'light' | 'moderate' | 'heavy'; provenance: string
  is_active: boolean; archived_at: string | null; archived_by: string | null
  managers: { id: number; name: string; email: string }[]; alert_count: number; open_alert: { id: number; severity: Severity } | null
  reading_count: number; current_level: number | null; recalculated_from?: string | null; changed?: string[]
}
export interface BuildingOptions {
  roof_types: { id: string; label: string; absorptance: number; emissivity: number; u_in: number }[]
  building_types: string[]; managers: { id: number; name: string; email: string }[]; plan: { width_m: number; depth_m: number }; id_pattern: string
}

export interface KinfraWeather {
  available: boolean; location: { name: string; latitude: number; longitude: number }; mode: string; requested_source: 'live' | 'sample'
  error?: string; hint?: string; last_attempt?: string | null; last_error?: { at: string; error: string }
  is_live?: boolean; data_class?: string | null; provider?: string; provider_note?: string; fetched_at?: string | null
  freshness?: { current: { state: string; age_minutes: number | null }; forecast: { state: string; age_minutes: number | null } }
  current?: { time: string; temperature_2m: number; relative_humidity_2m: number | null; apparent_temperature: number | null; wind_speed_10m: number | null; shortwave_radiation: number | null; precipitation: number | null }
  hourly?: { time: string; temperature_2m: number | null; relative_humidity_2m: number | null; apparent_temperature: number | null; shortwave_radiation: number | null; precipitation_probability: number | null }[]
  daily?: { date: string; t_max: number; t_min: number; class: string; reason: string; departure_c?: number; normal_c?: number }[]
  history?: { label: string; days: number } | null
}
export interface WeatherStatus {
  mode: string; open_meteo: { last_success: string | null; freshness: { state: string; age_minutes: number | null } }
  nasa_power: { last_success: string | null; window: [string, string] | null }; imd: { connected: boolean; reason: string }
  recent_attempts: { provider: string; kind: string; status: string; error: string | null; fetched_at: string }[]
}

// ---------------- Milestone 5 ----------------
export interface FixOption {
  id: string; label: string; group: string; modelled: boolean; applicable: boolean; reason: string | null
  what: string; changes: string; caveat: string; quantity: number; unit: string
  capex: { low: number; central: number; high: number; edited: boolean }; life_yr: number; om_pct: number
}
export interface FixMetrics {
  peak_t_in: number; peak_wbgt: number; shift_mean_t_in: number; shift_mean_wbgt: number; shift_peak_wbgt: number
  shift_hours: number; shift_hours_high_or_worse: number; shift_hours_critical: number
  worker_hours_high_or_worse: number; worker_hours_critical: number; excess_degC_above_ref: number; thresholds: Thresholds
}
export interface FixResult {
  building_id: string; building_name: string; measures: string[]; measure_labels: string[]; overrides: Record<string, number>
  reference_period: string; baseline: FixMetrics; with_fix: FixMetrics; change: Record<string, number>
  singles: { id: string; label: string; shift_mean_wbgt_drop: number; worker_hours_high_avoided: number }[]
  series: { ts: string; t_out: number; base_t_in: number; fix_t_in: number; base_wbgt: number; fix_wbgt: number; base_roof: number; fix_roof: number }[]
  notes: string[]; data_class: string; caveat: string
}
export interface RoiCase { productivity_per_year: number; npv: number; payback_years: number | null; cashflows: number[] }
export interface RoiFinance {
  items: { id: string; label: string; quantity: number; unit: string; capex: number; capex_low: number; capex_high: number; om_per_year: number; life_yr: number; kwh_used_per_year: number; kwh_generated_per_year: number }[]
  capex: number; capex_low: number; capex_high: number; om_per_year: number; energy_net_per_year: number
  kwh_generated_per_year: number; kwh_used_per_year: number; excess_degC_drop: number
  cases: { low: RoiCase; central: RoiCase; high: RoiCase }; cumulative_discounted_central: number[]
  break_even_value_per_worker_shift: number | null; npv_without_productivity: number
  annual_worker_hours_high_avoided: number; cost_per_worker_hour_avoided: number | null
  assumptions: Record<string, number>; source: { title: string; url: string; finding: string }; not_counted: string[]
}
export interface RoiResult {
  building_id: string; building_name: string; measures: string[]; measure_labels: string[]
  heat: { baseline: FixMetrics; with_fix: FixMetrics; change: Record<string, number> }; finance: RoiFinance; data_class: string; caveat: string
}
export interface RoiAssumptions {
  values: Record<string, number>; notes: Record<string, string>; defaults: Record<string, number>
  limits: Record<string, [number, number]>; source: { title: string; url: string; finding: string }
}
export interface BudgetPick {
  building_id: string; measures: string[]; labels: string[]; capex: number; npv: number; npv_low: number; npv_high: number
  payback_years: number | null; worker_hours_avoided: number; shift_mean_wbgt_drop: number; critical_hours_avoided: number
  why: string[]; baseline: { shift_hours_high_or_worse: number; shift_hours_critical: number; worker_hours_high_or_worse: number; shift_mean_wbgt: number }
}
export interface BudgetTotals { capex: number; npv: number; worker_hours_avoided: number; objective_value: number; buildings: number }
export interface BudgetResult {
  run_id: number; budget: number; objective: string; objective_label: string; max_measures: number; status: string; solver: string
  candidates_tested: number; buildings_in_scope: number; selected: BudgetPick[]; skipped: { building_id: string; reason: string }[]
  totals: BudgetTotals; greedy: { totals: BudgetTotals; selected: { building_id: string; labels: string[]; capex: number }[] }
  frontier: (BudgetTotals & { budget: number })[]; seconds: number; notes: string[]; created_at?: string; created_by?: string
}
export interface FixPlan {
  id: number; name: string; building_id: string; measures: string[]; measure_labels: string[]; source: string; budget_run_id: number | null
  summary: { capex: number; npv_low: number; npv_central: number; npv_high: number; payback_years: number | null; annual_worker_hours_high_avoided: number
    baseline: Record<string, number>; with_fix: Record<string, number>; data_class: string }
  notes: string | null; status: string; created_by: string; created_at: string
}

// ---------------- Milestones 6-8 ----------------
export type ActionStatus = 'todo' | 'in_progress' | 'blocked' | 'done' | 'verified' | 'reopened' | 'cancelled'
export type Priority = 'low' | 'medium' | 'high' | 'critical'
export interface VerificationCheck {
  state: 'pass' | 'fail' | 'insufficient' | 'manual'; message?: string; shift_hours?: number; window?: [string, string]
  observed_shift_mean_wbgt?: number; counterfactual_shift_mean_wbgt?: number; observed_drop?: number; expected_drop?: number | null
  ratio?: number | null; pass_rule?: string; data_class?: string
}
export interface WorkOrder {
  id: number; building_id: string; building_name: string; plan_id: number | null; alert_id: number | null
  title: string; description: string | null; kind: string; measures: string[]; measure_labels: string[]
  priority: Priority; status: ActionStatus; assignee_id: number | null; assignee: { id: number; name: string; email: string } | null
  due_date: string | null; overdue: boolean; plant_date: string; estimated_cost: number | null
  expected: { shift_mean_wbgt_drop: number; worker_hours_high_avoided_month: number; source: string } | null
  created_by: string; created_at: string; updated_at: string; started_at: string | null; completed_at: string | null; completed_sim_ts: string | null
  completed_by: string | null; applied_to_model: boolean; verified_at: string | null; verified_by: string | null
  verification: { check: VerificationCheck | null; note: string | null; manual: boolean } | null; blocked_reason: string | null
  events?: { id: number; ts: string; sim_ts: string | null; type: string; detail: string; user_email: string | null; reason: string | null }[]
  comments?: { id: number; ts: string; sim_ts: string | null; user_name: string; user_email: string; body: string }[]
  plan?: { id: number; name: string; summary: FixPlan['summary'] } | null
}
export interface ActionSummary { todo: number; in_progress: number; blocked: number; done: number; verified: number; reopened: number; cancelled: number; open: number; overdue: number; total: number; awaiting_verification: number }

export interface CopilotToolCall { name: string; input: Record<string, unknown>; ok: boolean; summary: string; link: string | null; via?: string }
export interface CopilotProposal {
  kind: 'work_order' | 'acknowledge_alert'; building_id: string; title: string
  measures?: string[]; priority?: Priority; due_date?: string | null; alert_id?: number; severity?: string; workflow?: string
}
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export interface CopilotCard { type: string; tool: string; title: string; link: string | null; data: any }
export interface CopilotContext { page?: string; building_id?: string; measures?: string[]; budget_inr?: number }
export interface CopilotReply {
  mode: 'claude' | 'offline'; model: string | null; answer: string; tool_calls: CopilotToolCall[]; proposals: CopilotProposal[]; notice?: string
  cards: CopilotCard[]; errors: { tool: string; error: string }[]; context: CopilotContext
  evidence: { tools: string[]; buildings: string[]; data_note: string }
}

export interface DeviceHealth { state: 'online' | 'stale' | 'offline' | 'never' | 'disabled'; last_seen_at: string | null; age_seconds: number | null; accepted_24h: number; rejected_24h: number; issues: string[]; last_error: string | null }
export interface Device {
  id: string; name: string; site: 'demo' | 'kinfra'; building_id: string | null; location: string | null; sensors: string[]
  key_prefix: string; is_test: boolean; expected_interval_s: number; is_active: boolean; created_by: string; created_at: string
  last_seen_at: string | null; firmware: string | null; notes: string | null; health: DeviceHealth
}
export interface SensorReading {
  id: number; device_id: string; site: string; building_id: string | null; ts: string; received_at: string
  t_in: number | null; rh_in: number | null; t_globe: number | null; t_roof: number | null; battery_v: number | null; rssi: number | null
  wbgt_calc: number | null; level: number; flags: string[]; data_class: string
}
export interface SenseSource { id: 'synthetic' | 'ml' | 'iot' | 'ornl'; label: string; available: boolean; reason?: string | null; data_class?: string; model?: string; test_mae_vs_physics?: number; devices?: Device[]; note?: string }
export interface KinfraSense {
  available: boolean; site: string; archetype: Record<string, number | string>; weather_source: 'live' | 'sample'; message?: string
  weather: { data_class?: string; is_live?: boolean; fetched_at?: string | null; freshness?: { current: { state: string; age_minutes: number | null } }; provider?: string; interpolated_values?: number; error?: string; hint?: string }
  series?: { ts: string; t_out: number; rh_out: number; ghi: number; t_in_est: number; wbgt_est: number; t_roof_est: number; t_in_ml?: number }[]
  ml?: { available: boolean; reason?: string; model?: string; label?: string; test_mae_t_in?: number }
  devices: Device[]; sensor_readings: SensorReading[]; labels?: Record<string, string>
}
export interface MlGate { name: string; passed: boolean; detail?: string | number }
export interface MlModel {
  id: number; name: string; version: number; algorithm: string; target: string; status: 'candidate' | 'promoted' | 'retired' | 'rejected'
  data_class: string; created_at: string; created_by: string; promoted_at: string | null; promoted_by: string | null; kind: string
  test_mae: number; baseline: Record<string, number | string>; gates: { passed: boolean; checks: MlGate[] }; validated_for: string[]; not_for: string[]
  intended_use: string; card: Record<string, unknown> & { metrics: { validation_by_algorithm: Record<string, Record<string, number>>; skipped_algorithms: Record<string, string>; unseen_sheds?: { mae_t_in: number; mae_wbgt: number }; test: Record<string, number> }; data: Record<string, unknown> }
}
export interface OrnlEvaluation {
  scenario: string; zone: string; split: string | null; options: { scenarios: string[]; zones: string[] }
  series: { ts: string; measured: number; predicted: number; t_out: number }[]; mae: number | null
  model: string; status: string; feature_config: string; test_mae: number; zone_holdout_mae: number | null; statements: string[]; citation: string; label: string
}
export interface MlDataset { id: string; title: string; kind: string; url: string; licence: string; how: string; raw_files: string[]; raw_folder: string; processed: { rows: number; data_class: string; is_sample: boolean; time_range: [string, string] | null; issues: string[] } | null }
export interface MlBuildingPrediction { available: boolean; model: string; label: string; test_mae_t_in: number; building_id: string; mae_vs_physics_window: number | null; series: { ts: string; t_in_ml: number; wbgt_ml: number; t_in_physics: number; wbgt_physics: number }[] }
