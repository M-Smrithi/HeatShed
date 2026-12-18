"""IoT ingestion: ESP32 (or any HTTP/MQTT-bridged) sensors posting indoor readings.

* Each device has an ID and a secret key. Only the SHA-256 of the key is stored; the key is shown
  once when the device is created or rotated.
* Readings are validated (ranges, timestamps, duplicates, rate) and quality-flagged (stuck values,
  spikes). Rejected payloads are kept in sensor_rejects with the reason.
* Data class: "MEASURED (sensor)" for real devices; "TEST DEVICE (not a real measurement)" for
  devices marked as test devices (for example the simulator script). The two are never mixed.
* WBGT from a sensor is CALCULATED from measured air temperature, humidity and a black-globe
  thermometer (indoor formula 0.7·Tnwb + 0.3·Tg, natural wet bulb estimated with Stull). It is not
  a certified WBGT instrument. Without a globe sensor no WBGT is calculated.
* The response tells the device the current heat level so a buzzer/LED can react locally.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from app.db import connect
from app.services import heatalert
from app.thermal.model import stull_wet_bulb

RANGES = {"t_in": (-10, 70), "rh_in": (0, 100), "t_globe": (-10, 90), "t_roof": (-10, 95), "battery_v": (0, 6), "rssi": (-130, 0)}
SENSOR_KEYS = ("t_in", "rh_in", "t_globe", "t_roof")
MIN_GAP_S = 10
FUTURE_TOLERANCE = timedelta(minutes=5)
MAX_AGE = timedelta(days=7)
LEVEL_LABEL = {0: "Normal", 1: "Caution", 2: "Elevated", 3: "Severe"}


class IoTError(ValueError):
    def __init__(self, msg, status=422, reject=None):
        super().__init__(msg)
        self.status = status
        self.reject = reject   # reason to record in sensor_rejects (written after the rollback)


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def key_hash(k):
    return hashlib.sha256(k.encode()).hexdigest()


def _public(con, d):
    d = dict(d)
    d.pop("key_hash", None)
    d["sensors"] = json.loads(d["sensors"])
    d["is_test"] = bool(d["is_test"])
    d["is_active"] = bool(d["is_active"])
    d["health"] = health(con, d)
    return d


def create_device(user, v):
    with connect() as con:
        if con.execute("SELECT 1 FROM devices WHERE id=?", (v["id"],)).fetchone():
            raise IoTError(f"Device ID {v['id']} already exists", 409)
        if v["site"] == "demo":
            b = con.execute("SELECT is_active FROM buildings WHERE id=?", (v.get("building_id"),)).fetchone()
            if b is None:
                raise IoTError("A device on the demo estate must be linked to a building")
        key = "hsk_" + secrets.token_urlsafe(24)
        con.execute("INSERT INTO devices (id, name, site, building_id, location, sensors, key_hash, key_prefix, is_test, expected_interval_s, "
                    "created_by, created_at, notes) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (v["id"], v["name"], v["site"], v.get("building_id") if v["site"] == "demo" else None, v.get("location"),
                     json.dumps(v["sensors"]), key_hash(key), key[:8], int(v.get("is_test", False)), v.get("expected_interval_s", 60),
                     user["email"], _iso(_now()), v.get("notes")))
        d = _public(con, con.execute("SELECT * FROM devices WHERE id=?", (v["id"],)).fetchone())
    return {**d, "key": key, "key_note": "Copy this key now. HeatShed stores only its hash and cannot show it again."}


def rotate_key(did):
    key = "hsk_" + secrets.token_urlsafe(24)
    with connect() as con:
        n = con.execute("UPDATE devices SET key_hash=?, key_prefix=? WHERE id=?", (key_hash(key), key[:8], did)).rowcount
    if not n:
        raise IoTError("Device not found", 404)
    return {"id": did, "key": key, "key_note": "The old key stops working now. Copy this key; it is shown once."}


def set_active(did, active):
    with connect() as con:
        if not con.execute("UPDATE devices SET is_active=? WHERE id=?", (int(active), did)).rowcount:
            raise IoTError("Device not found", 404)
        return _public(con, con.execute("SELECT * FROM devices WHERE id=?", (did,)).fetchone())


def list_devices(building_ids=None, site=None):
    with connect() as con:
        out = []
        for r in con.execute("SELECT * FROM devices ORDER BY site, id"):
            if site and r["site"] != site:
                continue
            if building_ids is not None and (r["site"] != "demo" or r["building_id"] not in building_ids) and r["site"] != "kinfra":
                continue
            out.append(_public(con, r))
        return out


def health(con, d):
    """online / stale / offline / never, plus battery, signal and recent quality."""
    now = _now()
    last = datetime.fromisoformat(d["last_seen_at"]) if d.get("last_seen_at") else None
    if not d.get("is_active", 1):
        state = "disabled"
    elif last is None:
        state = "never"
    elif now - last <= timedelta(seconds=3 * d["expected_interval_s"]):
        state = "online"
    elif now - last <= timedelta(hours=1):
        state = "stale"
    else:
        state = "offline"
    since = _iso(now - timedelta(hours=24))
    acc = con.execute("SELECT COUNT(*) FROM sensor_readings WHERE device_id=? AND received_at>=?", (d["id"], since)).fetchone()[0]
    rej = con.execute("SELECT COUNT(*) FROM sensor_rejects WHERE device_id=? AND received_at>=?", (d["id"], since)).fetchone()[0]
    lr = con.execute("SELECT battery_v, rssi, flags FROM sensor_readings WHERE device_id=? ORDER BY ts DESC LIMIT 1", (d["id"],)).fetchone()
    issues = []
    if lr is not None:
        if lr["battery_v"] is not None and lr["battery_v"] < 3.4:
            issues.append(f"Low battery ({lr['battery_v']} V)")
        if lr["rssi"] is not None and lr["rssi"] < -80:
            issues.append(f"Weak Wi-Fi signal ({lr['rssi']} dBm)")
        issues += json.loads(lr["flags"])
    if rej and rej > acc:
        issues.append("More rejected than accepted payloads in the last 24 h")
    return {"state": state, "last_seen_at": d.get("last_seen_at"),
            "age_seconds": round((now - last).total_seconds()) if last else None,
            "accepted_24h": acc, "rejected_24h": rej, "issues": issues, "last_error": d.get("last_error")}


def _reject(con, did, reason, payload):
    con.execute("INSERT INTO sensor_rejects (device_id, received_at, reason, payload) VALUES (?,?,?,?)",
                (did, _iso(_now()), reason, json.dumps(payload, default=str)[:2000]))
    if did:
        con.execute("UPDATE devices SET last_error=? WHERE id=?", (reason, did))


def _wbgt(t, rh, tg):
    if t is None or rh is None or tg is None:
        return None
    tnwb = float(stull_wet_bulb(t, rh)) + 0.1 * (tg - t)
    return round(0.7 * tnwb + 0.3 * tg, 2)


def _level(con, d, wbgt, t_in):
    cfg_all = heatalert.get_config(con)
    wc = "moderate"
    if d["building_id"]:
        r = con.execute("SELECT workload_class FROM buildings WHERE id=?", (d["building_id"],)).fetchone()
        wc = r["workload_class"] if r else wc
    cfg, s = cfg_all[wc], heatalert.get_settings(con)
    th = heatalert.thresholds(cfg)
    lw = 0 if wbgt is None else 3 if wbgt >= th["red"] else 2 if wbgt >= th["orange"] else 1 if wbgt >= th["yellow"] else 0
    li = 0 if t_in is None else 3 if t_in >= s["indoor_temp_critical"] else 2 if t_in >= s["indoor_temp_high"] else 1 if t_in >= s["indoor_temp_medium"] else 0
    return max(lw, li)


def ingest(device_id, key, payload: dict):
    """One reading. Returns what the device should do (level, buzzer) or raises IoTError.
    Rejected payloads are recorded in sensor_rejects in a separate transaction."""
    try:
        return _ingest(device_id, key, payload)
    except IoTError as e:
        if e.reject:
            with connect() as con:
                known = con.execute("SELECT 1 FROM devices WHERE id=?", (device_id,)).fetchone() and e.status != 401
                _reject(con, device_id if known else None, e.reject, payload if known else {"device_id": device_id})
        raise


def _ingest(device_id, key, payload: dict):
    now = _now()
    with connect() as con:
        d = con.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
        if d is None or not key or not secrets.compare_digest(d["key_hash"], key_hash(key)):
            raise IoTError("Unknown device or wrong key", 401, reject="unknown device or wrong key")
        d = dict(d)
        if not d["is_active"]:
            raise IoTError("Device is disabled", 403, reject="device disabled")
        try:
            ts = datetime.fromisoformat(str(payload["ts"]).replace("Z", "+00:00")) if payload.get("ts") else now
            if ts.tzinfo is None:
                raise ValueError
        except (ValueError, TypeError):
            raise IoTError("Bad timestamp: use ISO 8601 with a time zone, or omit it", reject="bad timestamp (use ISO 8601 with a time zone)")
        if ts > now + FUTURE_TOLERANCE:
            raise IoTError("Timestamp is in the future: check the device clock (NTP)", reject="timestamp in the future (check the device clock)")
        if ts < now - MAX_AGE:
            raise IoTError("Timestamp older than 7 days", reject="timestamp older than 7 days")
        vals = {}
        for k, (lo, hi) in RANGES.items():
            v = payload.get(k)
            if v is None:
                continue
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise IoTError(f"{k} must be a number", reject=f"{k} is not a number")
            if not lo <= v <= hi:
                raise IoTError(f"{k}={v} is outside the plausible range {lo}..{hi}", reject=f"{k}={v} outside {lo}..{hi}")
            vals[k] = float(v)
        if not any(k in vals for k in SENSOR_KEYS):
            raise IoTError("No sensor values in the payload", reject="no sensor values")
        t_iso = _iso(ts)
        if con.execute("SELECT 1 FROM sensor_readings WHERE device_id=? AND ts=?", (device_id, t_iso)).fetchone():
            return {"accepted": False, "duplicate": True, "message": "Already received (same device and timestamp)"}
        prev = con.execute("SELECT * FROM sensor_readings WHERE device_id=? ORDER BY ts DESC LIMIT 10", (device_id,)).fetchall()
        if prev and abs((ts - datetime.fromisoformat(prev[0]["ts"])).total_seconds()) < MIN_GAP_S:
            raise IoTError(f"Too frequent: send at most one reading per {MIN_GAP_S} seconds", 429, reject=f"sent faster than once per {MIN_GAP_S} s")
        flags = []
        if len(prev) >= 9 and "t_in" in vals and all(p["t_in"] == vals["t_in"] for p in prev[:9]):
            flags.append("Air temperature unchanged for 10 readings (sensor may be stuck)")
        if prev and "t_in" in vals and prev[0]["t_in"] is not None:
            gap_min = max(1.0, abs((ts - datetime.fromisoformat(prev[0]["ts"])).total_seconds()) / 60)
            if abs(vals["t_in"] - prev[0]["t_in"]) > 5 and gap_min <= 5:
                flags.append("Air temperature jumped more than 5 °C within 5 minutes")
        if "t_globe" in vals and "t_in" in vals and vals["t_globe"] < vals["t_in"] - 3:
            flags.append("Globe much colder than air: check the globe sensor")
        wbgt = _wbgt(vals.get("t_in"), vals.get("rh_in"), vals.get("t_globe"))
        level = _level(con, d, wbgt, vals.get("t_in"))
        data_class = "TEST DEVICE (not a real measurement)" if d["is_test"] else "MEASURED (sensor)"
        con.execute("INSERT INTO sensor_readings (device_id, site, building_id, ts, received_at, seq, t_in, rh_in, t_globe, t_roof, battery_v, rssi, "
                    "wbgt_calc, level, flags, data_class) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (device_id, d["site"], d["building_id"], t_iso, _iso(now), payload.get("seq"), vals.get("t_in"), vals.get("rh_in"),
                     vals.get("t_globe"), vals.get("t_roof"), vals.get("battery_v"), vals.get("rssi"), wbgt, level, json.dumps(flags), data_class))
        con.execute("UPDATE devices SET last_seen_at=?, last_status='ok', last_error=NULL, firmware=COALESCE(?, firmware) WHERE id=?",
                    (_iso(now), payload.get("firmware"), device_id))
        # Notify on two consecutive readings at Elevated or worse, at most every 30 minutes per device.
        if level >= 2 and prev and (prev[0]["level"] or 0) >= 2:
            recent = con.execute("SELECT 1 FROM notifications WHERE kind='sensor' AND link=? AND ts>=?",
                                 (f"/heatsense?device={device_id}", _iso(now - timedelta(minutes=30)))).fetchone()
            if not recent:
                admins, managers = heatalert._people_for_building(con, d["building_id"]) if d["building_id"] else (
                    [r[0] for r in con.execute("SELECT id FROM users WHERE role='admin' AND is_active=1")], [])
                heatalert._notify(con, admins + managers, None, "sensor", "critical" if level == 3 else "high",
                                  f"{'Test device' if d['is_test'] else 'Sensor'} {device_id}: {LEVEL_LABEL[level]} heat",
                                  f"{data_class}. WBGT (calculated) {wbgt if wbgt is not None else 'n/a'} °C, air {vals.get('t_in')} °C.",
                                  f"/heatsense?device={device_id}")
    return {"accepted": True, "ts": t_iso, "level": level, "level_label": LEVEL_LABEL[level], "buzzer": level >= 3, "led": ["green", "yellow", "orange", "red"][level],
            "wbgt_calc": wbgt, "flags": flags, "data_class": data_class}


def readings(device_id=None, building_id=None, site=None, hours=24):
    since = _iso(_now() - timedelta(hours=hours))
    with connect() as con:
        sql, args = "SELECT * FROM sensor_readings WHERE ts>=?", [since]
        for col, v in (("device_id", device_id), ("building_id", building_id), ("site", site)):
            if v:
                sql += f" AND {col}=?"
                args.append(v)
        rows = [dict(r) for r in con.execute(sql + " ORDER BY ts", args)]
    for r in rows:
        r["flags"] = json.loads(r["flags"])
    return rows


def rejects(device_id=None, limit=50):
    with connect() as con:
        sql, args = "SELECT * FROM sensor_rejects", []
        if device_id:
            sql += " WHERE device_id=?"
            args.append(device_id)
        return [dict(r) for r in con.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit))]
