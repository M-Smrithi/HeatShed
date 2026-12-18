"""SQLite database: schema, connection helper and first-run seeding.

One file (backend/heatshed.db by default). Every table that holds numbers has a
`provenance` column so the UI can always say where a value came from.
"""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from app.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS estates (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, crs TEXT NOT NULL,
  description TEXT, provenance TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS buildings (
  id TEXT PRIMARY KEY, estate_id TEXT NOT NULL REFERENCES estates(id),
  name TEXT NOT NULL, use_type TEXT, footprint TEXT NOT NULL,
  centroid_x REAL, centroid_y REAL, floor_area_m2 REAL, width_m REAL, depth_m REAL, height_m REAL,
  roof_type TEXT, roof_label TEXT, has_insulation INTEGER, ach REAL, machine_w_m2 REAL,
  workers INTEGER, workload_class TEXT, acclimatised INTEGER, provenance TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS weather (
  estate_id TEXT NOT NULL, ts TEXT NOT NULL, t_out REAL, rh_out REAL, ghi REAL,
  provenance TEXT NOT NULL, PRIMARY KEY (estate_id, ts)
);
CREATE TABLE IF NOT EXISTS readings (
  building_id TEXT NOT NULL REFERENCES buildings(id), ts TEXT NOT NULL,
  t_in REAL, rh_in REAL, t_roof REAL, t_globe_est REAL, t_nwb_est REAL, wbgt_est REAL, t_out REAL,
  provenance TEXT NOT NULL, PRIMARY KEY (building_id, ts)
);
CREATE TABLE IF NOT EXISTS alert_config (
  workload_class TEXT PRIMARY KEY, reference_wbgt REAL NOT NULL,
  yellow_offset REAL NOT NULL, red_offset REAL NOT NULL,
  persistence_readings INTEGER NOT NULL, clear_margin REAL NOT NULL,
  escalate_after_hours INTEGER NOT NULL, source_note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alert_actions (
  level INTEGER PRIMARY KEY, actions TEXT NOT NULL, source_note TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alert_state (
  building_id TEXT PRIMARY KEY, current_level INTEGER NOT NULL DEFAULT 0,
  recent_raw TEXT NOT NULL DEFAULT '[]', recent_clear TEXT NOT NULL DEFAULT '[]',
  open_alert_id INTEGER
);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, building_id TEXT NOT NULL REFERENCES buildings(id),
  status TEXT NOT NULL, current_level INTEGER NOT NULL, max_level INTEGER NOT NULL,
  opened_ts TEXT NOT NULL, last_ts TEXT NOT NULL, closed_ts TEXT,
  peak_wbgt_est REAL, trigger TEXT NOT NULL,
  acknowledged_level INTEGER NOT NULL DEFAULT 0, acknowledged_by TEXT, acknowledged_ts TEXT,
  red_since_ts TEXT, escalated INTEGER NOT NULL DEFAULT 0, escalated_ts TEXT
);
CREATE TABLE IF NOT EXISTS alert_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, alert_id INTEGER NOT NULL REFERENCES alerts(id),
  ts TEXT NOT NULL, type TEXT NOT NULL, detail TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sim_state (
  id INTEGER PRIMARY KEY CHECK (id = 1), start_ts TEXT NOT NULL, end_ts TEXT NOT NULL,
  demo_start_ts TEXT NOT NULL, cursor_ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_readings_ts ON readings(ts);
CREATE INDEX IF NOT EXISTS idx_alerts_building ON alerts(building_id);
"""

TS_FMT = "%Y-%m-%dT%H:%M"


def ts_str(dt: datetime) -> str:
    return dt.strftime(TS_FMT)


def parse_ts(s: str) -> datetime:
    return datetime.strptime(s, TS_FMT)


@contextmanager
def connect():
    path = get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init_schema():
    """Create the base (version 1) tables, then apply any pending migrations."""
    from app.migrations import migrate
    with connect() as con:
        con.executescript(SCHEMA)
        migrate(con)


def row_to_building(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["footprint"] = json.loads(d["footprint"])
    d["has_insulation"] = bool(d["has_insulation"])
    d["acclimatised"] = bool(d["acclimatised"])
    if "is_active" in d:
        d["is_active"] = bool(d["is_active"])
    d["retrofits"] = json.loads(d["retrofits"]) if d.get("retrofits") else []
    return d


def ensure_seeded():
    """Create tables and, if the database is empty, build the fictional demo estate."""
    init_schema()
    with connect() as con:
        empty = con.execute("SELECT COUNT(*) FROM buildings").fetchone()[0] == 0
    if empty:
        from app.seed import seed_demo
        seed_demo()
    else:
        # Upgraded databases: make sure new default settings and the satellite layer exist.
        from app.services import heatalert, satellite
        with connect() as con:
            con.executemany("INSERT OR IGNORE INTO app_settings VALUES (?,?,?)",
                            [(k, v, n) for k, (v, n) in heatalert.DEFAULT_SETTINGS.items()])
        satellite.ingest_folder()   # files already ingested are skipped (matched by SHA-256)
    from app.services.auth import ensure_demo_accounts
    ensure_demo_accounts()
