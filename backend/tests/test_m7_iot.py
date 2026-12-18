"""Milestone 7: IoT ingestion, device health, HeatSense sources, KINFRA real-data mode."""
from datetime import datetime, timedelta, timezone

import httpx
import json

from app.config import BACKEND_DIR
from app.services.weather import service as wsvc

NOW = lambda m=0: (datetime.now(timezone.utc) - timedelta(minutes=m)).isoformat(timespec="seconds")


def _device(client, did, **kw):
    body = {"id": did, "name": f"Sensor {did}", "site": "demo", "building_id": "B-12", "sensors": ["t_in", "rh_in", "t_globe"], **kw}
    r = client.post("/api/iot/devices", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _post(anon, did, key, **vals):
    return anon.post("/api/iot/readings", json={"device_id": did, **vals}, headers={"X-Device-Key": key})


def test_device_key_shown_once_and_hashed(client, anon):
    d = _device(client, "ESP32-T01")
    assert d["key"].startswith("hsk_") and "key_hash" not in d
    listed = next(x for x in client.get("/api/iot/devices").json() if x["id"] == "ESP32-T01")
    assert "key" not in listed and "key_hash" not in listed and listed["key_prefix"] == d["key"][:8]
    assert listed["health"]["state"] == "never"
    assert client.post("/api/iot/devices", json={"id": "esp32-t01", "name": "dup", "site": "demo", "building_id": "B-12"}).status_code == 409


def test_ingest_validation_and_measured_label(client, anon):
    d = _device(client, "ESP32-T02")
    k = d["key"]
    assert _post(anon, "ESP32-T02", "wrong", t_in=30).status_code == 401
    assert _post(anon, "ESP32-T02", k, t_in=120).status_code == 422
    assert _post(anon, "ESP32-T02", k, ts=NOW(-30), t_in=30).status_code == 422          # 30 min in the future
    assert _post(anon, "ESP32-T02", k, ts="2026-01-01T10:00", t_in=30).status_code == 422  # no time zone
    assert _post(anon, "ESP32-T02", k, battery_v=3.9).status_code == 422                   # no sensor values
    r = _post(anon, "ESP32-T02", k, ts=NOW(5), t_in=33.0, rh_in=70, t_globe=36.0, battery_v=3.3, rssi=-85)
    assert r.status_code == 200 and r.json()["data_class"] == "MEASURED (sensor)" and r.json()["wbgt_calc"] > 28
    assert _post(anon, "ESP32-T02", k, ts=NOW(5), t_in=33.0).json()["duplicate"] is True
    assert _post(anon, "ESP32-T02", k, ts=NOW(5), t_in=33.0, seq=2).json()["duplicate"] is True
    assert _post(anon, "ESP32-T02", k, ts=NOW(4.95), t_in=33.1).status_code == 429          # 3 s later
    dev = next(x for x in client.get("/api/iot/devices").json() if x["id"] == "ESP32-T02")
    assert dev["health"]["state"] == "online" and any("Low battery" in i for i in dev["health"]["issues"])
    assert any("Weak Wi-Fi" in i for i in dev["health"]["issues"])
    rej = client.get("/api/iot/rejects", params={"device_id": "ESP32-T02"}).json()
    assert len(rej) >= 4 and all(x["reason"] for x in rej)


def test_level_buzzer_and_notification(client, anon, manager):
    d = _device(client, "ESP32-T03")
    for i, m in enumerate((3, 2)):
        r = _post(anon, "ESP32-T03", d["key"], ts=NOW(m), t_in=41.0, rh_in=75, t_globe=46.0).json()
    assert r["level"] == 3 and r["buzzer"] is True and r["led"] == "red"
    notes = manager.get("/api/notifications").json()["items"]       # B-12 belongs to the manager
    assert any(n["kind"] == "sensor" and "ESP32-T03" in n["title"] for n in notes)


def test_test_device_is_never_labelled_measured(client, anon):
    d = _device(client, "SIM-T04", is_test=True)
    r = _post(anon, "SIM-T04", d["key"], t_in=30.0, rh_in=60).json()
    assert r["data_class"].startswith("TEST DEVICE")
    rows = client.get("/api/iot/readings", params={"device_id": "SIM-T04"}).json()["readings"]
    assert rows and all(x["data_class"].startswith("TEST DEVICE") for x in rows)


def test_stuck_sensor_flag_and_disable(client, anon):
    d = _device(client, "ESP32-T05")
    for i in range(11):
        r = _post(anon, "ESP32-T05", d["key"], ts=NOW(30 - i), t_in=31.0).json()
    assert any("stuck" in f for f in r["flags"])
    client.post("/api/iot/devices/ESP32-T05/disable")
    assert _post(anon, "ESP32-T05", d["key"], t_in=31.2).status_code == 403
    new = client.post("/api/iot/devices/ESP32-T05/rotate-key").json()["key"]
    client.post("/api/iot/devices/ESP32-T05/enable")
    assert _post(anon, "ESP32-T05", d["key"], t_in=31.3).status_code == 401
    assert _post(anon, "ESP32-T05", new, t_in=31.3).status_code == 200


def test_device_management_is_admin_only_and_scoped(client, manager):
    assert manager.post("/api/iot/devices", json={"id": "FM-01", "name": "x", "site": "demo", "building_id": "B-12"}).status_code == 403
    assert manager.post("/api/iot/devices/ESP32-T01/rotate-key").status_code == 403
    _device(client, "ESP32-T06", building_id="B-01")
    ids = [d["id"] for d in manager.get("/api/iot/devices").json()]
    assert "ESP32-T06" not in ids
    assert manager.get("/api/iot/readings", params={"device_id": "ESP32-T06"}).status_code == 403
    assert manager.get("/api/iot/readings").status_code == 422


def test_sources_listing(client):
    s = client.get("/api/heatsense/sources/B-12").json()
    ids = {x["id"]: x for x in s["sources"]}
    assert ids["synthetic"]["available"] and ids["iot"]["available"]      # devices were registered for B-12 above
    assert "SIMULATED" in ids["synthetic"]["data_class"]


def test_kinfra_mode_never_substitutes(client):
    from app.db import connect
    with connect() as con:
        con.execute("DELETE FROM weather_observations")
    r = client.get("/api/heatsense/kinfra").json()
    assert r["available"] is False and "Nothing is substituted" in r["message"] and "series" not in r
    s = client.get("/api/heatsense/kinfra", params={"source": "sample", "roof_type": "metal_bare"}).json()
    assert s["available"] and "SAMPLE" in s["weather"]["data_class"] and len(s["series"]) == 168
    assert "hypothetical" in s["labels"]["t_in_est"].lower()
    cool = client.get("/api/heatsense/kinfra", params={"source": "sample", "roof_type": "metal_cool_coated"}).json()
    assert max(x["t_in_est"] for x in cool["series"]) < max(x["t_in_est"] for x in s["series"])


def test_kinfra_mode_with_live_weather(client):
    payload = json.loads((BACKEND_DIR.parent / "data" / "sample" / "weather" / "open_meteo_forecast_sample.json").read_text())
    payload.pop("_sample_note")
    c = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, json=payload)))
    assert wsvc.refresh_live(c)["ok"]
    r = client.get("/api/heatsense/kinfra").json()
    assert r["available"] and r["weather"]["is_live"] and "Open-Meteo" in r["weather"]["data_class"]
