"""Database migrations. Each step runs once, in order, and is recorded in schema_version.

Version 1 = the Milestone 1 schema (created by db.SCHEMA).
Add new steps to the end of MIGRATIONS; never edit a step that has already shipped.
"""
from datetime import datetime, timezone

MIGRATIONS: list[tuple[int, str, str]] = [
    (2, "Milestone 3: users, sessions, roles, assignments, audit log, building active flag", """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('admin', 'manager')),
  password_hash TEXT NOT NULL,
  is_active INTEGER NOT NULL DEFAULT 1,
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS building_assignments (
  user_id INTEGER NOT NULL REFERENCES users(id),
  building_id TEXT NOT NULL REFERENCES buildings(id),
  PRIMARY KEY (user_id, building_id)
);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  sim_ts TEXT,
  user_id INTEGER,
  user_email TEXT,
  action TEXT NOT NULL,
  object_type TEXT,
  object_id TEXT,
  detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
ALTER TABLE buildings ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1;
"""),
    (3, "Milestone 4: alert workflow, advisories, notifications, scenarios, baselines, satellite, weather, archiving", """
ALTER TABLE alerts ADD COLUMN workflow TEXT NOT NULL DEFAULT 'open';
ALTER TABLE alerts ADD COLUMN severity TEXT NOT NULL DEFAULT 'medium';
ALTER TABLE alerts ADD COLUMN rule TEXT NOT NULL DEFAULT 'wbgt';
ALTER TABLE alerts ADD COLUMN source_class TEXT NOT NULL DEFAULT 'SIMULATED EVENT';
ALTER TABLE alerts ADD COLUMN assigned_to INTEGER;
ALTER TABLE alerts ADD COLUMN assigned_at TEXT;
ALTER TABLE alerts ADD COLUMN resolved_by TEXT;
ALTER TABLE alerts ADD COLUMN resolved_at TEXT;
ALTER TABLE alerts ADD COLUMN resolution_reason TEXT;
ALTER TABLE alerts ADD COLUMN scenario_id INTEGER;
ALTER TABLE alert_events ADD COLUMN user_email TEXT;
ALTER TABLE alert_events ADD COLUMN reason TEXT;
CREATE TABLE IF NOT EXISTS alert_comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id INTEGER NOT NULL REFERENCES alerts(id),
  ts TEXT NOT NULL, sim_ts TEXT, user_id INTEGER, user_name TEXT, user_email TEXT, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS advisories (
  id INTEGER PRIMARY KEY AUTOINCREMENT, estate_id TEXT NOT NULL, status TEXT NOT NULL, level INTEGER NOT NULL,
  max_level INTEGER NOT NULL, severity TEXT NOT NULL, opened_ts TEXT NOT NULL, last_ts TEXT NOT NULL, closed_ts TEXT,
  peak_t_out REAL, trigger TEXT NOT NULL, source_class TEXT NOT NULL, scenario_id INTEGER
);
CREATE TABLE IF NOT EXISTS advisory_state (
  estate_id TEXT PRIMARY KEY, level INTEGER NOT NULL DEFAULT 0, recent_raw TEXT NOT NULL DEFAULT '[]',
  recent_clear TEXT NOT NULL DEFAULT '[]', open_id INTEGER
);
CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, note TEXT);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id), ts TEXT NOT NULL, sim_ts TEXT,
  kind TEXT NOT NULL, severity TEXT, title TEXT NOT NULL, body TEXT, link TEXT, read_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, read_at);
CREATE TABLE IF NOT EXISTS scenario_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, label TEXT NOT NULL, params TEXT NOT NULL,
  started_by TEXT, started_at TEXT NOT NULL, start_sim_ts TEXT NOT NULL, end_sim_ts TEXT NOT NULL,
  status TEXT NOT NULL, stopped_at TEXT
);
CREATE TABLE IF NOT EXISTS readings_baseline (
  building_id TEXT NOT NULL, ts TEXT NOT NULL, t_in REAL, rh_in REAL, t_roof REAL, t_globe_est REAL, t_nwb_est REAL,
  wbgt_est REAL, t_out REAL, provenance TEXT NOT NULL, PRIMARY KEY (building_id, ts)
);
INSERT OR IGNORE INTO readings_baseline SELECT * FROM readings;
CREATE TABLE IF NOT EXISTS weather_baseline AS SELECT * FROM weather;
CREATE TABLE IF NOT EXISTS satellite_observations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, file_name TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE,
  satellite TEXT, acquisition_date TEXT, product_id TEXT, scene_cloud_cover REAL, processing_note TEXT,
  crs TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, res_m REAL NOT NULL,
  bounds_native TEXT NOT NULL, bounds_latlon TEXT NOT NULL, nodata_rule TEXT NOT NULL,
  valid_pixels INTEGER NOT NULL, total_pixels INTEGER NOT NULL, stats TEXT NOT NULL, campus TEXT NOT NULL,
  usable_for_campus INTEGER NOT NULL, status TEXT NOT NULL, issues TEXT NOT NULL, source TEXT NOT NULL,
  image_file TEXT NOT NULL, image_bounds_latlon TEXT NOT NULL, ingested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS weather_observations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, kind TEXT NOT NULL, is_live INTEGER NOT NULL,
  fetched_at TEXT NOT NULL, valid_from TEXT, valid_to TEXT, latitude REAL, longitude REAL,
  payload TEXT NOT NULL, status TEXT NOT NULL, error TEXT
);
ALTER TABLE buildings ADD COLUMN archived_at TEXT;
ALTER TABLE buildings ADD COLUMN archived_by TEXT;
-- carry Milestone 3 alerts into the new workflow fields
UPDATE alerts SET severity = CASE max_level WHEN 3 THEN 'critical' WHEN 2 THEN 'high' ELSE 'medium' END;
UPDATE alerts SET workflow = CASE WHEN escalated=1 THEN 'escalated' WHEN acknowledged_by IS NOT NULL THEN 'acknowledged' ELSE 'open' END;
UPDATE alerts SET workflow='resolved', resolved_by='System (upgrade)', resolved_at=closed_ts,
  resolution_reason='Heat condition had already cleared before the alert workflow existed (upgraded from Milestone 3).'
  WHERE status='closed';
"""),
    (4, "Milestone 5: HeatFix plans and Budget Optimiser runs", """
CREATE TABLE IF NOT EXISTS budget_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, created_by TEXT NOT NULL,
  params TEXT NOT NULL, result TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fix_plans (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, building_id TEXT NOT NULL REFERENCES buildings(id),
  measures TEXT NOT NULL, source TEXT NOT NULL, budget_run_id INTEGER REFERENCES budget_runs(id),
  summary TEXT NOT NULL, notes TEXT, status TEXT NOT NULL DEFAULT 'proposed',
  created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fix_plans_building ON fix_plans(building_id);
"""),
    (5, "Milestone 6: HeatAction work orders, installed retrofits", """
ALTER TABLE buildings ADD COLUMN retrofits TEXT NOT NULL DEFAULT '[]';
CREATE TABLE IF NOT EXISTS actions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, building_id TEXT NOT NULL REFERENCES buildings(id),
  plan_id INTEGER REFERENCES fix_plans(id), alert_id INTEGER REFERENCES alerts(id),
  title TEXT NOT NULL, description TEXT, kind TEXT NOT NULL DEFAULT 'retrofit',
  measures TEXT NOT NULL DEFAULT '[]', priority TEXT NOT NULL DEFAULT 'medium',
  status TEXT NOT NULL DEFAULT 'todo', assignee_id INTEGER REFERENCES users(id),
  due_date TEXT, estimated_cost REAL, expected TEXT,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, created_sim_ts TEXT, updated_at TEXT NOT NULL,
  started_at TEXT, completed_at TEXT, completed_sim_ts TEXT, completed_by TEXT,
  applied_to_model INTEGER NOT NULL DEFAULT 0, retrofits_before TEXT,
  verified_at TEXT, verified_by TEXT, verification TEXT, blocked_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_actions_building ON actions(building_id, status);
CREATE TABLE IF NOT EXISTS action_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, action_id INTEGER NOT NULL REFERENCES actions(id),
  ts TEXT NOT NULL, sim_ts TEXT, type TEXT NOT NULL, detail TEXT, user_email TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS action_comments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, action_id INTEGER NOT NULL REFERENCES actions(id),
  ts TEXT NOT NULL, sim_ts TEXT, user_id INTEGER NOT NULL, user_name TEXT NOT NULL, user_email TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS copilot_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, user_email TEXT NOT NULL, mode TEXT NOT NULL,
  tools TEXT NOT NULL, question_chars INTEGER NOT NULL, error TEXT
);
"""),
    (6, "Milestones 7-8: IoT devices and sensor readings, ML model registry", """
CREATE TABLE IF NOT EXISTS devices (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, site TEXT NOT NULL, building_id TEXT REFERENCES buildings(id), location TEXT,
  sensors TEXT NOT NULL, key_hash TEXT NOT NULL, key_prefix TEXT NOT NULL, is_test INTEGER NOT NULL DEFAULT 0,
  expected_interval_s INTEGER NOT NULL DEFAULT 60, is_active INTEGER NOT NULL DEFAULT 1,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, last_seen_at TEXT, last_status TEXT, last_error TEXT, firmware TEXT, notes TEXT
);
CREATE TABLE IF NOT EXISTS sensor_readings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT NOT NULL REFERENCES devices(id), site TEXT NOT NULL, building_id TEXT,
  ts TEXT NOT NULL, received_at TEXT NOT NULL, seq INTEGER,
  t_in REAL, rh_in REAL, t_globe REAL, t_roof REAL, battery_v REAL, rssi REAL,
  wbgt_calc REAL, level INTEGER, flags TEXT NOT NULL DEFAULT '[]', data_class TEXT NOT NULL,
  UNIQUE(device_id, ts)
);
CREATE INDEX IF NOT EXISTS idx_sensor_dev_ts ON sensor_readings(device_id, ts);
CREATE TABLE IF NOT EXISTS sensor_rejects (
  id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT, received_at TEXT NOT NULL, reason TEXT NOT NULL, payload TEXT
);
CREATE TABLE IF NOT EXISTS ml_models (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, version INTEGER NOT NULL, algorithm TEXT NOT NULL, target TEXT NOT NULL,
  status TEXT NOT NULL, data_class TEXT NOT NULL, path TEXT NOT NULL, card TEXT NOT NULL,
  created_at TEXT NOT NULL, created_by TEXT NOT NULL, promoted_at TEXT, promoted_by TEXT, UNIQUE(name, version)
);
"""),
]


def current_version(con) -> int:
    con.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL, description TEXT, applied_at TEXT NOT NULL)")
    row = con.execute("SELECT MAX(version) FROM schema_version").fetchone()
    return row[0] or 1


def migrate(con) -> list[int]:
    """Apply pending migrations. Returns the versions applied."""
    applied = []
    have = current_version(con)
    for version, desc, sql in MIGRATIONS:
        if version <= have:
            continue
        con.executescript(sql)
        con.execute("INSERT INTO schema_version VALUES (?,?,?)", (version, desc, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        applied.append(version)
    return applied


def latest_version() -> int:
    return max(v for v, _, _ in MIGRATIONS)
