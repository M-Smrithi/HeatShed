"""Milestone 4: satellite ingestion, weather service, scenarios, alert workflow, notifications,
Admin building management. Real network is never used (weather calls use httpx.MockTransport)."""
import hashlib
import json

import httpx
import pytest

from app.config import BACKEND_DIR
from app.db import connect
from app.services import satellite, scenarios
from app.services.weather import providers, service

RAW = BACKEND_DIR.parent / "data" / "raw" / "landsat" / "KINFRA_Landsat_LST_20251031.tif"
RAW_SHA = "4487328a9c2968a76905d0770d6f58494b77bdc40a84048197952272b79294bc"
SAMPLES = BACKEND_DIR.parent / "data" / "sample" / "weather"


# ------------------------------------------------------------------ satellite
def test_landsat_ingested_with_real_stats_and_raw_file_unchanged(client):
    obs = client.get("/api/satellite/observations").json()
    assert len(obs) == 1
    o = obs[0]
    assert o["valid_pixels"] == 209 and o["total_pixels"] == 961 and o["res_m"] == pytest.approx(100)
    st = o["stats"]
    assert st["min_c"] == pytest.approx(28.4885, abs=1e-3) and st["max_c"] == pytest.approx(31.8587, abs=1e-3)
    assert st["mean_c"] == pytest.approx(29.154, abs=1e-3)
    assert o["campus"]["pixels_touching"] == 69 and o["campus"]["valid_pixels_touching"] == 0
    assert o["usable_for_campus"] is False
    assert hashlib.sha256(RAW.read_bytes()).hexdigest() == RAW_SHA


def test_satellite_reingest_is_deduplicated(client):
    before = len(client.get("/api/satellite/observations").json())
    client.post("/api/satellite/ingest")
    assert len(client.get("/api/satellite/observations").json()) == before
    assert hashlib.sha256(RAW.read_bytes()).hexdigest() == RAW_SHA


def test_satellite_image_and_pixel_lookup(client, manager):
    oid = client.get("/api/satellite/observations").json()[0]["id"]
    img = client.get(f"/api/satellite/observations/{oid}/image.png")
    assert img.status_code == 200 and img.content[:8] == b"\x89PNG\r\n\x1a\n"
    campus = client.get(f"/api/satellite/observations/{oid}/pixel", params={"lat": 8.5539, "lon": 76.8585}).json()
    assert campus["inside"] and campus["value_c"] is None and campus["reason"]
    outside = client.get(f"/api/satellite/observations/{oid}/pixel", params={"lat": 9.5, "lon": 76.0}).json()
    assert outside["inside"] is False
    assert manager.post("/api/satellite/ingest").status_code == 403


def test_satellite_never_creates_alerts(fresh):
    before = fresh.get("/api/alerts").json()
    fresh.post("/api/satellite/ingest")
    assert fresh.get("/api/alerts").json() == before


# ------------------------------------------------------------------ weather
def _om_client(payload=None, status=200):
    def handler(req):
        assert req.url.host == "api.open-meteo.com"
        return httpx.Response(status, json=payload if payload is not None else json.loads((SAMPLES / "open_meteo_forecast_sample.json").read_text()))
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_open_meteo_parser_validates():
    good = json.loads((SAMPLES / "open_meteo_forecast_sample.json").read_text())
    d = providers.parse_open_meteo(good)
    assert len(d["hourly"]) == 168 and len(d["daily"]) == 7
    bad = {**good, "current": {**good["current"], "temperature_2m": 99}}
    with pytest.raises(providers.WeatherError, match="plausible"):
        providers.parse_open_meteo(bad)
    with pytest.raises(providers.WeatherError, match="missing 'hourly'"):
        providers.parse_open_meteo({k: v for k, v in good.items() if k != "hourly"})
    with pytest.raises(providers.WeatherError):
        providers.parse_open_meteo({"error": True, "reason": "bad"})


def test_nasa_power_parser_handles_fill_values():
    j = json.loads((SAMPLES / "nasa_power_hourly_sample.json").read_text())
    d = providers.parse_nasa_power(j)
    assert d["rows"] and d["missing_values"] >= 0
    j["properties"]["parameter"]["T2M"][next(iter(j["properties"]["parameter"]["T2M"]))] = -999.0
    assert providers.parse_nasa_power(j)["rows"][0]["t_air"] is None


def test_live_weather_unavailable_is_reported_not_replaced(client):
    with connect() as con:
        con.execute("DELETE FROM weather_observations")
    r = service.refresh_live(_om_client(status=503))
    assert r["ok"] is False and "503" in r["error"]
    w = client.get("/api/weather/kinfra").json()
    assert w["available"] is False and "503" in w["error"] and w["data_class"] is None


def test_live_weather_success_then_failure_keeps_last_good_with_age(client):
    with connect() as con:
        con.execute("DELETE FROM weather_observations")
    assert service.refresh_live(_om_client())["ok"]
    w = client.get("/api/weather/kinfra").json()
    assert w["available"] and w["is_live"] and w["freshness"]["current"]["state"] == "fresh"
    assert "Open-Meteo" in w["data_class"]
    service.refresh_live(_om_client(status=500))
    w = client.get("/api/weather/kinfra").json()
    assert w["available"] and w["last_error"]["error"].endswith("500")


def test_sample_weather_is_labelled_sample(client):
    w = client.get("/api/weather/kinfra", params={"source": "sample"}).json()
    assert w["is_live"] is False and "SAMPLE" in w["data_class"] and w["fetched_at"] is None
    assert all(d["class"] in ("normal", "hot", "heatwave", "unknown") for d in w["daily"])


def test_heatwave_rule():
    assert service.classify_day(38.0, (33.0, 60))["class"] == "heatwave"
    assert service.classify_day(36.5, (31.0, 60))["class"] == "hot"      # departure ok but below 37
    assert "cannot be checked" in service.classify_day(38.0, None)["reason"]


def test_weather_refresh_is_admin_only(manager):
    assert manager.post("/api/weather/refresh").status_code == 403


# ------------------------------------------------------------------ scenarios
def _peak(client, bid, a, b):
    rs = client.get(f"/api/buildings/{bid}/readings", params={"scope": "all"}).json()["readings"]
    return max(r["wbgt_est"] for r in rs if a < r["ts"] <= b)


def test_scenarios_are_admin_only(manager):
    assert manager.get("/api/scenarios").status_code == 403
    assert manager.post("/api/scenarios/start", json={"kind": "heatwave"}).status_code == 403
    assert manager.post("/api/scenarios/stop").status_code == 403
    assert manager.get("/api/scenarios/active").status_code == 200


def test_heatwave_scenario_raises_values_labels_them_and_stop_restores(fresh):
    cur = fresh.get("/api/sim/state").json()["cursor_ts"]
    hist = fresh.get("/api/buildings/B-12/readings", params={"scope": "all"}).json()["readings"]
    sc = fresh.post("/api/scenarios/start", json={"kind": "critical", "duration_hours": 48}).json()
    end = sc["end_sim_ts"]
    assert fresh.post("/api/scenarios/start", json={"kind": "heatwave"}).status_code == 409
    after = fresh.get("/api/buildings/B-12/readings", params={"scope": "all"}).json()["readings"]
    assert [r for r in after if r["ts"] <= cur] == [r for r in hist if r["ts"] <= cur]   # history untouched
    assert _peak(fresh, "B-12", cur, end) > max(r["wbgt_est"] for r in hist if cur < r["ts"] <= end) + 1
    assert all("SIMULATED scenario" in r["provenance"] for r in after if r["ts"] > cur)
    cmp = fresh.get(f"/api/scenarios/{sc['id']}/compare").json()
    b12 = next(b for b in cmp["buildings"] if b["building_id"] == "B-12")
    assert b12["scenario"]["peak_wbgt"] > b12["baseline"]["peak_wbgt"]
    fresh.post("/api/sim/advance", json={"hours": 12})
    assert any(a["severity"] == "critical" and a["scenario_id"] == sc["id"] for a in fresh.get("/api/alerts").json())
    fresh.post("/api/scenarios/stop")
    now = fresh.get("/api/sim/state").json()["cursor_ts"]
    restored = fresh.get("/api/buildings/B-12/readings", params={"scope": "all"}).json()["readings"]
    assert [r for r in restored if r["ts"] > now] == [r for r in hist if r["ts"] > now]
    assert fresh.get("/api/scenarios/active").json()["active"] is None


def test_normal_scenario_removes_heatwave(fresh):
    cur = fresh.get("/api/sim/state").json()["cursor_ts"]
    sc = fresh.post("/api/scenarios/start", json={"kind": "normal", "duration_hours": 96}).json()
    with connect() as con:
        hot = con.execute("SELECT MAX(t_out) FROM weather_baseline WHERE ts>? AND ts<=?", (cur, sc["end_sim_ts"])).fetchone()[0]
        now = con.execute("SELECT MAX(t_out) FROM weather WHERE ts>? AND ts<=?", (cur, sc["end_sim_ts"])).fetchone()[0]
    assert now < hot - 1.5


def test_custom_scenario_validation(fresh):
    assert fresh.post("/api/scenarios/start", json={"kind": "custom", "temp_offset_c": 50}).status_code == 422
    assert fresh.post("/api/scenarios/start", json={"kind": "custom", "building_id": "NOPE-1", "ach": 1}).status_code == 422
    r = fresh.post("/api/scenarios/start", json={"kind": "custom", "temp_offset_c": 2, "solar_factor": 1.1, "duration_hours": 24})
    assert r.status_code == 200
    fresh.post("/api/scenarios/stop")


def test_demo_reset_restores_whole_world(fresh):
    with connect() as con:
        base = con.execute("SELECT SUM(wbgt_est) FROM readings").fetchone()[0]
    fresh.post("/api/scenarios/start", json={"kind": "heatwave"})
    fresh.post("/api/sim/advance", json={"hours": 24})
    fresh.post("/api/sim/reset")
    with connect() as con:
        assert con.execute("SELECT SUM(wbgt_est) FROM readings").fetchone()[0] == pytest.approx(base)
        assert con.execute("SELECT COUNT(*) FROM scenario_runs WHERE status='active'").fetchone()[0] == 0


# ------------------------------------------------------------------ alert workflow
def _open_alert(c, building_ids=None):
    c.post("/api/sim/advance", json={"hours": 8})
    al = [a for a in c.get("/api/alerts", params={"status": "open"}).json()
          if building_ids is None or a["building_id"] in building_ids]
    assert al, "the demo heatwave should produce open alerts"
    return al[0]


def test_alert_lifecycle_records_who_when_why(fresh, manager):
    a = _open_alert(fresh, {"B-12"})
    aid = a["id"]
    assert a["source_class"] == "SIMULATED EVENT" and a["severity"] in ("medium", "high", "critical")
    assert fresh.post(f"/api/alerts/{aid}/transition", json={"action": "resolve"}).status_code == 422   # reason required
    mgr_id = manager.get("/api/auth/me").json()["id"]
    r = fresh.post(f"/api/alerts/{aid}/transition", json={"action": "assign", "assignee_id": mgr_id, "reason": "Shift lead"}).json()
    assert r["workflow"] == "assigned" and r["assignee"]["id"] == mgr_id
    r = manager.post(f"/api/alerts/{aid}/comments", json={"body": "Opened roof vents, extra water station."})
    assert r.status_code == 201 and r.json()["comments"][-1]["user_email"] == "manager@heatshed.demo"
    r = manager.post(f"/api/alerts/{aid}/transition", json={"action": "resolve", "reason": "Fans repaired"}).json()
    assert r["workflow"] == "resolved" and r["resolved_by"] == "Demo Facility Manager" and r["resolution_reason"] == "Fans repaired"
    assert fresh.post(f"/api/alerts/{aid}/acknowledge").status_code == 409
    r = fresh.post(f"/api/alerts/{aid}/transition", json={"action": "reopen", "reason": "Still hot"}).json()
    assert r["workflow"] == "reopened"
    ev = {e["type"]: e for e in r["events"]}
    assert ev["resolved"]["user_email"] == "manager@heatshed.demo" and ev["resolved"]["reason"] == "Fans repaired"
    assert ev["reopened"]["reason"] == "Still hot" and ev["assigned"]["user_email"] == "admin@heatshed.demo"
    audit = fresh.get("/api/admin/audit", params={"action": "alert_resolve"}).json()["entries"]
    assert audit and audit[0]["object_id"] == str(aid)


def test_manager_cannot_assign_others_or_touch_other_buildings(fresh, manager):
    a = _open_alert(fresh)
    admin_id = fresh.get("/api/auth/me").json()["id"]
    mine = [x for x in manager.get("/api/alerts").json()]
    if mine:
        r = manager.post(f"/api/alerts/{mine[0]['id']}/transition", json={"action": "assign", "assignee_id": admin_id})
        assert r.status_code == 403
    other = next((x for x in fresh.get("/api/alerts").json() if x["building_id"] not in ("B-06", "B-08", "B-12", "B-13", "B-14", "B-16")), None)
    if other:
        assert manager.post(f"/api/alerts/{other['id']}/transition", json={"action": "resolve", "reason": "x"}).status_code == 403
        assert manager.post(f"/api/alerts/{other['id']}/comments", json={"body": "x"}).status_code == 403
    assert a


def test_alert_filters_and_summary(fresh):
    _open_alert(fresh)
    s = fresh.get("/api/alerts/summary").json()
    assert s["active"] == s["active_medium"] + s["active_high"] + s["active_critical"]
    crit = fresh.get("/api/alerts", params={"severity": "critical"}).json()
    assert all(a["severity"] == "critical" for a in crit)
    assert fresh.get("/api/alerts", params={"severity": "extreme"}).status_code == 422
    q = fresh.get("/api/alerts", params={"q": "B-12"}).json()
    assert all(a["building_id"] == "B-12" for a in q)


def test_dedup_one_alert_per_building_episode(fresh):
    fresh.post("/api/sim/advance", json={"hours": 30})
    with connect() as con:
        n = con.execute("SELECT building_id, COUNT(*) c FROM alerts WHERE status='open' GROUP BY building_id HAVING c>1").fetchall()
    assert n == []


def test_notifications_in_app_only_and_per_user(fresh, manager):
    fresh.post("/api/sim/advance", json={"hours": 10})
    n = manager.get("/api/notifications").json()
    assert "No email, SMS or push" in n["note"]
    if n["items"]:
        nid = n["items"][0]["id"]
        assert fresh.post(f"/api/notifications/{nid}/read").status_code == 404   # someone else's
        assert manager.post(f"/api/notifications/{nid}/read").status_code == 200
    manager.post("/api/notifications/read-all")
    assert manager.get("/api/notifications").json()["unread"] == 0


def test_alert_settings_admin_only_and_validated(client, manager):
    assert manager.put("/api/alert-settings", json={"indoor_temp_high": 41}).status_code == 403
    assert client.put("/api/alert-settings", json={"indoor_temp_high": 50}).status_code == 422   # above critical
    r = client.put("/api/alert-settings", json={"indoor_temp_high": 40.5}).json()
    assert r["values"]["indoor_temp_high"] == 40.5
    client.put("/api/alert-settings", json={"indoor_temp_high": 40})


# ------------------------------------------------------------------ building management
NEW = {"id": "WH-101", "name": "Test warehouse", "use_type": "Warehouse", "x": 245, "y": 60, "width_m": 40, "depth_m": 30,
       "height_m": 8, "roof_type": "metal_painted_dark", "ach": 3, "machine_w_m2": 12, "workers": 30, "workload_class": "moderate"}


def test_building_management_end_to_end(fresh, manager):
    mgr_id = manager.get("/api/auth/me").json()["id"]
    r = fresh.post("/api/admin/buildings", json={**NEW, "manager_ids": [mgr_id]})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["id"] == "WH-101" and b["managers"][0]["id"] == mgr_id and b["floor_area_m2"] == 1200
    # duplicate custom ID (also case-insensitive) and bad ID format
    assert fresh.post("/api/admin/buildings", json={**NEW, "x": 245, "y": 200, "id": "wh-101"}).status_code == 409
    assert fresh.post("/api/admin/buildings", json={**NEW, "id": "warehouse 1"}).status_code == 422
    # overlapping placement is refused
    assert fresh.post("/api/admin/buildings", json={**NEW, "id": "WH-102"}).status_code == 422
    # appears in HeatScan / HeatSense lists, readings, diagnosis, and for the assigned manager
    assert "WH-101" in [x["id"] for x in fresh.get("/api/buildings").json()]
    assert len(fresh.get("/api/buildings/WH-101/readings", params={"scope": "all"}).json()["readings"]) == 720
    assert fresh.get("/api/buildings/WH-101/diagnosis").status_code == 200
    assert "WH-101" in [x["id"] for x in manager.get("/api/buildings").json()]
    # edit recalculates from the current simulated time
    cur = fresh.get("/api/sim/state").json()["cursor_ts"]
    before = fresh.get("/api/buildings/WH-101/readings", params={"scope": "all"}).json()["readings"]
    e = fresh.patch("/api/admin/buildings/WH-101", json={"roof_type": "metal_cool_coated", "ach": 10}).json()
    assert e["recalculated_from"] == cur and set(e["changed"]) == {"ach", "roof_type"}
    after = fresh.get("/api/buildings/WH-101/readings", params={"scope": "all"}).json()["readings"]
    assert [r for r in after if r["ts"] <= cur] == [r for r in before if r["ts"] <= cur]
    assert max(r["t_in"] for r in after if r["ts"] > cur) < max(r["t_in"] for r in before if r["ts"] > cur)
    # alerts on it, then archive keeps history
    fresh.post("/api/sim/advance", json={"hours": 10})
    n_alerts = len(fresh.get("/api/alerts", params={"building_id": "WH-101"}).json())
    assert fresh.post("/api/admin/buildings/WH-101/archive", json={"reason": "x"}).status_code == 422   # reason too short
    a = fresh.post("/api/admin/buildings/WH-101/archive", json={"reason": "Shed demolished"}).json()
    assert a["is_active"] is False and a["archived_by"] == "admin@heatshed.demo"
    assert "WH-101" not in [x["id"] for x in fresh.get("/api/buildings").json()]
    assert len(fresh.get("/api/buildings/WH-101/readings", params={"scope": "all"}).json()["readings"]) == 720
    assert len(fresh.get("/api/alerts", params={"building_id": "WH-101"}).json()) == n_alerts
    assert all(x["status"] == "closed" for x in fresh.get("/api/alerts", params={"building_id": "WH-101"}).json())
    assert fresh.patch("/api/admin/buildings/WH-101", json={"ach": 5}).status_code == 409
    assert "WH-101" in [x["id"] for x in fresh.get("/api/admin/buildings", params={"status": "archived"}).json()]
    # restore
    assert fresh.post("/api/admin/buildings/WH-101/restore").json()["is_active"] is True
    assert "WH-101" in [x["id"] for x in fresh.get("/api/buildings").json()]
    acts = [x["action"] for x in fresh.get("/api/admin/audit", params={"q": "WH-101"}).json()["entries"]]
    assert {"building_create", "building_update", "building_archive", "building_restore"} <= set(acts)
    fresh.post("/api/admin/buildings/WH-101/archive", json={"reason": "test cleanup"})


def test_building_search_and_filters(client):
    assert [b["id"] for b in client.get("/api/admin/buildings", params={"q": "assembly line"}).json()] == ["B-12"]
    ws = client.get("/api/admin/buildings", params={"use_type": "Warehouse", "status": "active"}).json()
    assert ws and all(b["use_type"] == "Warehouse" and b["is_active"] for b in ws)
    opts = client.get("/api/admin/building-options").json()
    assert opts["roof_types"] and opts["managers"] and "Warehouse" in opts["building_types"]


def test_facility_manager_denied_building_management_via_api(manager):
    assert manager.get("/api/admin/buildings").status_code == 403
    assert manager.get("/api/admin/building-options").status_code == 403
    assert manager.post("/api/admin/buildings", json={**NEW, "id": "FM-01"}).status_code == 403
    assert manager.patch("/api/admin/buildings/B-12", json={"ach": 20}).status_code == 403
    assert manager.post("/api/admin/buildings/B-12/archive", json={"reason": "not allowed"}).status_code == 403
    assert manager.post("/api/admin/buildings/B-12/restore").status_code == 403
