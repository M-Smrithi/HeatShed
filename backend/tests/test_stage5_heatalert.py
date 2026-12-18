import json
import sqlite3

import pytest

from app.db import SCHEMA
from app.migrations import migrate
from app.services import heatalert

CFG = {"reference_wbgt": 29.5, "yellow_offset": 1.5, "red_offset": 2.5,
       "persistence_readings": 2, "clear_margin": 0.5, "escalate_after_hours": 1}


def test_classify_bands():
    assert heatalert.classify(27.9, CFG) == 0
    assert heatalert.classify(28.0, CFG) == 1
    assert heatalert.classify(29.5, CFG) == 2
    assert heatalert.classify(32.0, CFG) == 3


@pytest.fixture()
def mem():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    migrate(con)  # Milestone 3/4 columns (workflow, severity, ...) live in migrations
    con.execute("INSERT INTO estates VALUES ('t','t','fictional_demo','local-metres','','synthetic')")
    con.execute("INSERT INTO buildings (id, estate_id, name, footprint, workload_class, provenance) "
                "VALUES ('X','t','X','{}','moderate','synthetic')")
    return con


def _run(con, values, start_hour=10):
    rows = [{"ts": f"2026-03-01T{start_hour + i:02d}:00", "wbgt_est": v, "t_in": 35, "rh_in": 50,
             "t_globe_est": 37, "t_out": 32} for i, v in enumerate(values)]
    heatalert._process_building(con, {"id": "X", "workload_class": "moderate"}, CFG, rows)
    return con.execute("SELECT * FROM alerts").fetchall(), con.execute("SELECT current_level FROM alert_state").fetchone()[0]


def test_single_spike_does_not_raise_alert(mem):
    alerts, level = _run(mem, [27, 33, 27, 27])
    assert alerts == [] and level == 0


def test_sustained_orange_opens_alert_with_explanation(mem):
    alerts, level = _run(mem, [27, 30, 30])
    assert level == 2 and len(alerts) == 1
    trig = json.loads(alerts[0]["trigger"])
    assert trig["level_name"] == "orange" and "simulated" in trig["explanation"]


def test_hysteresis_needs_margin_to_clear(mem):
    # Drops just under orange (29.3 > 29.5 - 0.5) must NOT lower the level.
    _, level = _run(mem, [30, 30, 29.3, 29.3])
    assert level == 2
    _, level = _run(mem, [27, 27], start_hour=14)
    assert level == 0
    assert mem.execute("SELECT status FROM alerts").fetchone()[0] == "closed"


def test_unacknowledged_red_escalates(mem):
    alerts, level = _run(mem, [33, 33, 33, 33])
    a = mem.execute("SELECT * FROM alerts").fetchone()
    assert level == 3 and a["escalated"] == 1
    assert "no email or SMS is sent" in mem.execute("SELECT detail FROM alert_events WHERE type='escalated'").fetchone()[0]


def test_api_alert_lifecycle_and_acknowledge(fresh):
    res = fresh.post("/api/sim/advance", json={"hours": 10}).json()  # into the afternoon heat
    assert res["new_events"], "afternoon of a heatwave day should produce alert events"
    open_alerts = fresh.get("/api/alerts", params={"status": "open"}).json()
    assert open_alerts
    a = open_alerts[0]
    assert a["recommended_actions"] and a["needs_acknowledgement"]
    acked = fresh.post(f"/api/alerts/{a['id']}/acknowledge", json={"by": "Shift supervisor"}).json()
    # Since Milestone 3 the signed-in user is recorded, not the free-text name.
    assert acked["acknowledged_by"] == "Demo Admin" and not acked["needs_acknowledgement"]
    assert any(e["type"] == "acknowledged" for e in acked["events"])


def test_acknowledge_unknown_alert_404(fresh):
    assert fresh.post("/api/alerts/999999/acknowledge", json={}).status_code == 404


def test_config_update_is_validated_and_applies_going_forward(fresh):
    assert fresh.put("/api/alert-config/moderate", json={"reference_wbgt": 99}).status_code == 422
    r = fresh.put("/api/alert-config/moderate", json={"reference_wbgt": 30.0}).json()
    assert r["thresholds"]["orange"] == 30.0 and "onward" in r["note"]
    fresh.put("/api/alert-config/moderate", json={"reference_wbgt": 29.5})  # restore default
