import type {
  AdminBuildingFull, Advisory, Alert, AlertConfig, AlertEvent, AlertFull, AlertSummary, AuditEntry, Building, BuildingOptions, Diagnosis,
  ActionSummary, BudgetResult, CopilotContext, CopilotReply, Device, FixOption, KinfraSense, MlBuildingPrediction, MlDataset, MlModel, OrnlEvaluation, SenseSource, SensorReading, WorkOrder, FixPlan, FixResult, KinfraWeather, Notification, RoiAssumptions, RoiResult, Reading, SatObservation, SatPixel, ScenarioCompare, ScenarioDef, ScenarioRun, SimState, SystemStatus, User,
  WeatherRow, WeatherStatus,
} from './types'

const TOKEN_KEY = 'heatshed_token'

/** Session token lives in sessionStorage: it is cleared when the browser tab closes. */
export const tokenStore = {
  get: () => { try { return sessionStorage.getItem(TOKEN_KEY) } catch { return null } },
  set: (t: string) => { try { sessionStorage.setItem(TOKEN_KEY, t) } catch { /* storage blocked */ } },
  clear: () => { try { sessionStorage.removeItem(TOKEN_KEY) } catch { /* storage blocked */ } },
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  const token = tokenStore.get()
  try {
    res = await fetch(`/api${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    })
  } catch {
    throw new Error('Cannot reach the HeatShed backend. Is it running on port 8000?')
  }
  if (res.status === 401 && !path.startsWith('/auth/login') && !path.startsWith('/auth/demo-login')) {
    let msg = 'Please sign in.'
    try { msg = (await res.json()).detail ?? msg } catch { /* ignore */ }
    tokenStore.clear()
    window.dispatchEvent(new CustomEvent('heatshed:unauthorized', { detail: msg }))
    throw new ApiError(401, msg)
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') msg = body.detail
      else if (Array.isArray(body.detail)) msg = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch { /* keep default */ }
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

/** Images behind auth: fetch with the bearer token and hand back an object URL. */
async function blobUrl(path: string): Promise<string> {
  const token = tokenStore.get()
  const res = await fetch(`/api${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!res.ok) throw new ApiError(res.status, `Image request failed (${res.status})`)
  return URL.createObjectURL(await res.blob())
}

const qs = (p: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams(Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => [k, String(v)])).toString()
  return s ? `?${s}` : ''
}
const post = (body?: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body ?? {}) })

export const api = {
  health: () => call<{ status: string; buildings_loaded: number; version: string }>('/health'),
  buildings: () => call<Building[]>('/buildings'),
  building: (id: string) => call<Building>(`/buildings/${id}`),
  readings: (id: string, hours = 48) =>
    call<{ readings: Reading[]; cursor_ts: string; data_status: string }>(`/buildings/${id}/readings?hours=${hours}`),
  weather: (hours = 48) => call<{ weather: WeatherRow[] }>(`/weather?hours=${hours}`),
  simState: () => call<SimState>('/sim/state'),
  advance: (hours: number) =>
    call<{ from_ts: string; to_ts: string; new_events: AlertEvent[] }>('/sim/advance', { method: 'POST', body: JSON.stringify({ hours }) }),
  reset: () => call<SimState>('/sim/reset', { method: 'POST' }),
  alerts: (status?: 'open' | 'closed') => call<Alert[]>(`/alerts${status ? `?status=${status}` : ''}`),
  acknowledge: (id: number) => call<Alert>(`/alerts/${id}/acknowledge`, { method: 'POST', body: '{}' }),
  diagnosis: (id: string, windowHours = 72) => call<Diagnosis>(`/buildings/${id}/diagnosis?window_hours=${windowHours}`),
  alertConfig: () => call<Record<string, AlertConfig>>('/alert-config'),
  updateAlertConfig: (cls: string, values: Partial<AlertConfig>) =>
    call<AlertConfig>(`/alert-config/${cls}`, { method: 'PUT', body: JSON.stringify(values) }),
  authConfig: () => call<{ demo_mode: boolean; session_hours: number; demo_accounts: { email: string; name: string; role: string }[] }>('/auth/config'),
  login: (email: string, password: string) =>
    call<{ token: string; expires_at: string; user: User }>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  demoLogin: (role: 'admin' | 'manager') =>
    call<{ token: string; expires_at: string; user: User }>('/auth/demo-login', { method: 'POST', body: JSON.stringify({ role }) }),
  me: () => call<User>('/auth/me'),
  logout: () => call<{ ok: boolean }>('/auth/logout', { method: 'POST' }),
  forgotPassword: () => call<{ ok: boolean; message: string }>('/auth/forgot-password', { method: 'POST' }),
  admin: {
    users: () => call<User[]>('/admin/users'),
    createUser: (u: { email: string; name: string; role: string; password: string; building_ids: string[] }) =>
      call<User>('/admin/users', { method: 'POST', body: JSON.stringify(u) }),
    updateUser: (id: number, v: Partial<{ name: string; role: string; is_active: boolean }>) =>
      call<User>(`/admin/users/${id}`, { method: 'PATCH', body: JSON.stringify(v) }),
    resetPassword: (id: number, password: string) =>
      call<{ ok: boolean }>(`/admin/users/${id}/password`, { method: 'POST', body: JSON.stringify({ password }) }),
    setBuildings: (id: number, building_ids: string[]) =>
      call<User>(`/admin/users/${id}/buildings`, { method: 'PUT', body: JSON.stringify({ building_ids }) }),
    buildings: (p: { q?: string; use_type?: string; status?: string; risk?: string } = {}) => call<AdminBuildingFull[]>(`/admin/buildings${qs(p)}`),
    buildingOptions: () => call<BuildingOptions>('/admin/building-options'),
    archiveBuilding: (id: string, reason: string) => call<AdminBuildingFull>(`/admin/buildings/${id}/archive`, post({ reason })),
    clearRetrofits: (id: string) => call<AdminBuildingFull & { removed: string[] }>(`/admin/buildings/${id}/clear-retrofits`, post()),
    restoreBuilding: (id: string) => call<AdminBuildingFull>(`/admin/buildings/${id}/restore`, post()),
    roofTypes: () => call<{ id: string; label: string }[]>('/admin/roof-types'),
    updateBuilding: (id: string, v: Record<string, unknown>) =>
      call<AdminBuildingFull>(`/admin/buildings/${id}`, { method: 'PATCH', body: JSON.stringify(v) }),
    createBuilding: (v: Record<string, unknown>) => call<AdminBuildingFull>('/admin/buildings', { method: 'POST', body: JSON.stringify(v) }),
    audit: (params: { action?: string; q?: string; limit?: number }) => {
      const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== '').map(([k, v]) => [k, String(v)]))
      return call<{ entries: AuditEntry[]; actions: string[] }>(`/admin/audit?${qs}`)
    },
    system: () => call<SystemStatus>('/admin/system'),
  },
  // ---- Milestone 4 ----
  alertList: (p: { status?: string; building_id?: string; workflow?: string; severity?: string; q?: string } = {}) => call<AlertFull[]>(`/alerts${qs(p)}`),
  alert: (id: number) => call<AlertFull>(`/alerts/${id}`),
  alertSummary: () => call<AlertSummary>('/alerts/summary'),
  ackAlert: (id: number) => call<AlertFull>(`/alerts/${id}/acknowledge`, post()),
  transition: (id: number, action: 'assign' | 'escalate' | 'resolve' | 'reopen', reason?: string, assignee_id?: number) =>
    call<AlertFull>(`/alerts/${id}/transition`, post({ action, reason, assignee_id })),
  comment: (id: number, body: string) => call<AlertFull>(`/alerts/${id}/comments`, post({ body })),
  assignees: (buildingId: string) => call<{ id: number; name: string; email: string; role: string }[]>(`/alert-assignees/${buildingId}`),
  advisories: () => call<Advisory[]>('/advisories'),
  alertSettings: () => call<{ values: Record<string, number>; notes: Record<string, string> }>('/alert-settings'),
  updateAlertSettings: (v: Record<string, number>) => call<{ values: Record<string, number> }>('/alert-settings', { method: 'PUT', body: JSON.stringify(v) }),
  notifications: () => call<{ items: Notification[]; unread: number; note: string }>('/notifications'),
  readNotification: (id: number) => call<{ ok: boolean }>(`/notifications/${id}/read`, post()),
  readAllNotifications: () => call<{ marked: number }>('/notifications/read-all', post()),
  scenarioActive: () => call<{ active: { id: number; kind: string; label: string; start_sim_ts: string; end_sim_ts: string; provenance: string } | null }>('/scenarios/active'),
  scenarios: () => call<{ scenarios: ScenarioDef[]; active: ScenarioRun | null; runs: ScenarioRun[]; cursor_ts: string; label: string }>('/scenarios'),
  startScenario: (body: Record<string, unknown>) => call<ScenarioRun>('/scenarios/start', post(body)),
  stopScenario: () => call<{ stopped: number; restored_after: string }>('/scenarios/stop', post()),
  compareScenario: (id: number) => call<ScenarioCompare>(`/scenarios/${id}/compare`),
  satObservations: () => call<SatObservation[]>('/satellite/observations'),
  satImage: (id: number) => blobUrl(`/satellite/observations/${id}/image.png`),
  satPixel: (id: number, lat: number, lon: number) => call<SatPixel>(`/satellite/observations/${id}/pixel${qs({ lat, lon })}`),
  kinfraWeather: (source: 'live' | 'sample') => call<KinfraWeather>(`/weather/kinfra?source=${source}`),
  weatherStatus: () => call<WeatherStatus>('/weather/status'),
  refreshWeather: (history = false) => call<Record<string, { ok: boolean; error?: string }>>(`/weather/refresh?include_history=${history}`, post()),
  // ---- Milestone 5 ----
  fixOptions: (bid: string) => call<{ building_id: string; options: FixOption[] }>(`/fix/options/${bid}`),
  fixCatalogue: () => call<{ measures: (FixOption & { unit_cost: { low: number; central: number; high: number; edited: boolean } })[]; source_note: string }>('/fix/catalogue'),
  setMeasureCost: (id: string, central: number | null) => call<unknown>(`/fix/catalogue/${id}`, { method: 'PUT', body: JSON.stringify({ central_unit_cost: central }) }),
  fixSimulate: (building_id: string, measures: string[]) => call<FixResult>('/fix/simulate', post({ building_id, measures })),
  roiEvaluate: (building_id: string, measures: string[], assumptions: Record<string, number> = {}) =>
    call<RoiResult>('/roi/evaluate', post({ building_id, measures, assumptions })),
  roiAssumptions: () => call<RoiAssumptions>('/roi/assumptions'),
  saveRoiAssumptions: (v: Record<string, number>) => call<{ values: Record<string, number> }>('/roi/assumptions', { method: 'PUT', body: JSON.stringify(v) }),
  optimise: (body: { budget_inr: number; objective: string; building_ids?: string[]; max_measures: number; assumptions?: Record<string, number> }) =>
    call<BudgetResult>('/budget/optimise', post(body)),
  budgetRuns: () => call<{ id: number; created_at: string; created_by: string; budget: number; objective: string; building_ids: string[] }[]>('/budget/runs'),
  budgetRun: (id: number) => call<BudgetResult>(`/budget/runs/${id}`),
  plans: (building_id?: string) => call<FixPlan[]>(`/plans${qs({ building_id })}`),
  savePlan: (body: { name: string; building_id: string; measures: string[]; source: string; budget_run_id?: number; notes?: string }) =>
    call<FixPlan>('/plans', post(body)),
  deletePlan: (id: number) => call<{ ok: boolean }>(`/plans/${id}`, { method: 'DELETE' }),
  // ---- Milestone 6: HeatAction, Copilot, reports ----
  actions: (p: { status?: string; priority?: string; building_id?: string; assignee_id?: number; overdue?: boolean; q?: string } = {}) =>
    call<WorkOrder[]>(`/actions${qs({ ...p, overdue: p.overdue ? 'true' : undefined })}`),
  action: (id: number) => call<WorkOrder>(`/actions/${id}`),
  actionSummary: () => call<ActionSummary>('/actions/summary'),
  createAction: (body: Record<string, unknown>) => call<WorkOrder>('/actions', post(body)),
  editAction: (id: number, v: Record<string, unknown>) => call<WorkOrder>(`/actions/${id}`, { method: 'PATCH', body: JSON.stringify(v) }),
  actionTransition: (id: number, action: string, reason?: string, apply_to_model?: boolean, verify_pass?: boolean) =>
    call<WorkOrder>(`/actions/${id}/transition`, post({ action, reason, apply_to_model, verify_pass })),
  actionComment: (id: number, body: string) => call<WorkOrder>(`/actions/${id}/comments`, post({ body })),
  actionVerification: (id: number) => call<import('./types').VerificationCheck>(`/actions/${id}/verification`),
  copilotStatus: () => call<{ mode: 'claude' | 'offline'; model: string | null; reason: string }>('/copilot/status'),
  copilotChat: (messages: { role: 'user' | 'assistant'; content: string }[], context?: CopilotContext) =>
    call<CopilotReply>('/copilot/chat', post({ messages, context: context ?? null })),
  download: async (path: string) => {
    const token = tokenStore.get()
    const res = await fetch(`/api${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
    if (!res.ok) { let m = `Download failed (${res.status})`; try { m = (await res.json()).detail ?? m } catch { /* not JSON */ } throw new ApiError(res.status, m) }
    const cd = res.headers.get('content-disposition') ?? ''
    const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? 'heatshed-download'
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 4000)
    return name
  },
  // ---- Milestone 7: sensors and HeatSense sources ----
  devices: (site?: string) => call<Device[]>(`/iot/devices${qs({ site })}`),
  createDevice: (body: Record<string, unknown>) => call<Device & { key: string; key_note: string }>('/iot/devices', post(body)),
  rotateDeviceKey: (id: string) => call<{ id: string; key: string; key_note: string }>(`/iot/devices/${id}/rotate-key`, post()),
  setDevice: (id: string, state: 'enable' | 'disable') => call<Device>(`/iot/devices/${id}/${state}`, post()),
  sensorReadings: (p: { device_id?: string; building_id?: string; site?: string; hours?: number }) => call<{ readings: SensorReading[]; count: number }>(`/iot/readings${qs(p)}`),
  sensorRejects: (device_id?: string) => call<{ id: number; device_id: string | null; received_at: string; reason: string }[]>(`/iot/rejects${qs({ device_id })}`),
  senseSources: (bid: string) => call<{ building_id: string; plant_clock: string; sources: SenseSource[] }>(`/heatsense/sources/${bid}`),
  kinfraSense: (p: { source: 'live' | 'sample'; roof_type?: string; ach?: number; machine_w_m2?: number }) => call<KinfraSense>(`/heatsense/kinfra${qs(p)}`),
  // ---- Milestone 8: ML ----
  mlModels: () => call<MlModel[]>('/ml/models'),
  mlDatasets: () => call<MlDataset[]>('/ml/datasets'),
  mlIngest: (id: string) => call<Record<string, unknown>>(`/ml/datasets/${id}/ingest`, post()),
  mlTrain: (body: { kind: string; dataset?: string; sheds?: number; algorithms?: string[]; config?: 'weather' | 'weather_hvac' }) => call<MlModel>('/ml/train', post(body)),
  ornlEvaluation: (scenario: string, zone: string, name = 'indoor_empirical_ornl_hvac') =>
    call<OrnlEvaluation>(`/ml/ornl/evaluation?scenario=${encodeURIComponent(scenario)}&zone=${encodeURIComponent(zone)}&name=${name}`),
  mlModelOp: (id: number, op: 'promote' | 'retire') => call<MlModel>(`/ml/models/${id}/${op}`, post()),
  mlPredictBuilding: (bid: string, hours = 72) => call<MlBuildingPrediction>(`/ml/predict/building/${bid}?hours=${hours}`),
  kinfra: () => call<GeoJSON.FeatureCollection & { metadata: Record<string, unknown> }>('/geo/kinfra-provisional'),
}
