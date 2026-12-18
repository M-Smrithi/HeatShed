"""HeatAlert: rule-based heat-risk detection, alert workflow, outdoor advisories, notifications.

Deterministic, configurable logic. The AI Copilot may explain alerts but never decides them.

BUILDING ALERTS (one per building per heat episode = de-duplication)
  Level from two rules, whichever is higher:
    * WBGT estimate vs the building's workload-class thresholds (alert_config table)
        1 = wbgt >= R - yellow_offset, 2 = wbgt >= R, 3 = wbgt >= R + red_offset
    * Estimated indoor air temperature vs app_settings indoor_temp_* thresholds
  Severity names: level 1 Medium, 2 High, 3 Critical. `severity` stores the PEAK of the episode;
  `current_severity` (API) is the severity right now while the condition is active.
  Anti-flicker: raise after `persistence_readings` consecutive readings at/above a level;
  lower after the same number below the band minus `clear_margin`.

  Two separate things are tracked:
    status   = the CONDITION: 'open' while the heat condition lasts, 'closed' once it clears
    workflow = what people did: open -> acknowledged -> assigned -> escalated -> resolved (-> reopened)

OUTDOOR ADVISORIES (estate level, Low / Medium) from outdoor air temperature thresholds.

Satellite observations never create alerts: they are historical surface-temperature context.
"""
import json
from datetime import timedelta

from app.db import connect, parse_ts, ts_str

LEVEL_NAMES = {0: "green", 1: "yellow", 2: "orange", 3: "red"}
SEVERITY = {0: "none", 1: "medium", 2: "high", 3: "critical"}
WORKFLOW = ("open", "acknowledged", "assigned", "escalated", "resolved", "reopened")

DEMO_NOTE = ("DEMO DEFAULT for the fictional estate, not taken from any standard. A competent "
             "person must set these values from the site's chosen guidance (for example ISO 7243 "
             "or ACGIH TLV tables) for workload, clothing and acclimatisation.")

DEFAULT_CONFIG = [
    # workload, reference_wbgt, yellow_offset, red_offset, persistence, clear_margin, escalate_after_hours
    ("light", 31.0, 1.5, 2.5, 2, 0.5, 1),
    ("moderate", 29.5, 1.5, 2.5, 2, 0.5, 1),
    ("heavy", 28.0, 1.5, 2.5, 2, 0.5, 1),
]

DEFAULT_SETTINGS = {
    "indoor_temp_medium": ("38.0", "Estimated indoor air temperature (°C) that raises a Medium alert. Demo default."),
    "indoor_temp_high": ("40.0", "Estimated indoor air temperature (°C) that raises a High alert. Demo default."),
    "indoor_temp_critical": ("43.0", "Estimated indoor air temperature (°C) that raises a Critical alert. Demo default."),
    "outdoor_low_c": ("34.0", "Outdoor air temperature (°C) for a Low outdoor heat advisory. Demo default."),
    "outdoor_medium_c": ("36.0", "Outdoor air temperature (°C) for a Medium outdoor heat advisory. Demo default."),
}

DEFAULT_ACTIONS = {
    1: ["Notify the shift supervisor", "Check drinking water is available at every work area",
        "Check fans, vents and doors are open and working"],
    2: ["Increase rest breaks following the site's work-rest schedule",
        "Move workers away from the hottest zones where possible",
        "Reduce or reschedule heavy and heat-generating tasks",
        "Supervisor checks on workers for signs of heat illness"],
    3: ["Start the site's emergency heat-response procedure",
        "Notify the site safety officer immediately",
        "Stop or move heavy work in the affected building as the procedure requires",
        "Make sure anyone feeling unwell gets first aid and medical help"],
}
ACTIONS_NOTE = "Demo default action list. Replace with the site's own occupational heat-response procedure."


# ------------------------------------------------------------------ configuration
def install_default_config(con):
    con.executemany("INSERT OR REPLACE INTO alert_config VALUES (?,?,?,?,?,?,?,?)",
                    [(*row, DEMO_NOTE) for row in DEFAULT_CONFIG])
    con.executemany("INSERT OR REPLACE INTO alert_actions VALUES (?,?,?)",
                    [(lvl, json.dumps(a), ACTIONS_NOTE) for lvl, a in DEFAULT_ACTIONS.items()])
    con.executemany("INSERT OR IGNORE INTO app_settings VALUES (?,?,?)",
                    [(k, v, n) for k, (v, n) in DEFAULT_SETTINGS.items()])


def get_config(con):
    return {r["workload_class"]: dict(r) for r in con.execute("SELECT * FROM alert_config")}


def get_settings(con):
    rows = {r["key"]: r for r in con.execute("SELECT * FROM app_settings")}
    out = {}
    for k, (v, note) in DEFAULT_SETTINGS.items():
        out[k] = float(rows[k]["value"]) if k in rows else float(v)
    return out


def thresholds(cfg):
    r = cfg["reference_wbgt"]
    return {"yellow": round(r - cfg["yellow_offset"], 2), "orange": r, "red": round(r + cfg["red_offset"], 2)}


def classify(wbgt, cfg, shift=0.0):
    t = thresholds(cfg)
    w = wbgt + shift
    return 3 if w >= t["red"] else 2 if w >= t["orange"] else 1 if w >= t["yellow"] else 0


def _classify_indoor(t_in, s, shift=0.0):
    t = t_in + shift
    return 3 if t >= s["indoor_temp_critical"] else 2 if t >= s["indoor_temp_high"] else 1 if t >= s["indoor_temp_medium"] else 0


def _levels(r, cfg, s, shift=0.0):
    w = classify(r["wbgt_est"], cfg, shift)
    i = _classify_indoor(r["t_in"], s, shift) if s else 0
    return (w, "wbgt") if w >= i else (i, "indoor_temp")


# ------------------------------------------------------------------ helpers
def _event(con, alert_id, ts, typ, detail, user=None, reason=None):
    con.execute("INSERT INTO alert_events (alert_id, ts, type, detail, user_email, reason) VALUES (?,?,?,?,?,?)",
                (alert_id, ts, typ, detail, user["email"] if user else None, reason))


def _notify(con, user_ids, sim_ts, kind, severity, title, body, link):
    from app.services.auth import iso, now_utc
    for uid in set(user_ids):
        con.execute("INSERT INTO notifications (user_id, ts, sim_ts, kind, severity, title, body, link) VALUES (?,?,?,?,?,?,?,?)",
                    (uid, iso(now_utc()), sim_ts, kind, severity, title, body, link))


def _people_for_building(con, building_id):
    admins = [r[0] for r in con.execute("SELECT id FROM users WHERE role='admin' AND is_active=1")]
    managers = [r[0] for r in con.execute(
        "SELECT u.id FROM users u JOIN building_assignments a ON a.user_id=u.id WHERE a.building_id=? AND u.is_active=1", (building_id,))]
    return admins, managers


def _active_scenario(con):
    r = con.execute("SELECT id FROM scenario_runs WHERE status='active' ORDER BY id DESC LIMIT 1").fetchone()
    return r[0] if r else None


def _trigger(reading, b, cfg, level, rule, s):
    t = thresholds(cfg)
    band = {1: "yellow", 2: "orange", 3: "red"}[level]
    sev = SEVERITY[level].capitalize()
    if rule == "wbgt":
        value, threshold, unit_desc = reading["wbgt_est"], t[band], f"estimated indoor WBGT ({b['workload_class']} work)"
    else:
        key = {1: "indoor_temp_medium", 2: "indoor_temp_high", 3: "indoor_temp_critical"}[level]
        value, threshold, unit_desc = reading["t_in"], s[key], "estimated indoor air temperature"
    return {
        "ts": reading["ts"], "level": level, "level_name": LEVEL_NAMES[level], "severity": SEVERITY[level],
        "rule": rule, "value": value, "threshold": threshold,
        "wbgt_est": reading["wbgt_est"], "t_in": reading["t_in"], "rh_in": reading["rh_in"],
        "t_globe_est": reading["t_globe_est"], "t_out": reading["t_out"],
        "workload_class": b["workload_class"], "thresholds": t,
        "indoor_thresholds": {"medium": s["indoor_temp_medium"], "high": s["indoor_temp_high"], "critical": s["indoor_temp_critical"]} if s else None,
        "persistence_readings": cfg["persistence_readings"],
        "explanation": (f"{sev}: the {unit_desc} was {value:.1f} °C, at or above the {sev.lower()} threshold of "
                        f"{threshold:.1f} °C, for {cfg['persistence_readings']} consecutive hourly readings. "
                        f"Values are model estimates from simulated data, not measurements."),
        "data_status": "simulated", "provenance": reading.get("provenance"),
    }


# ------------------------------------------------------------------ building engine
def _process_building(con, b, cfg, readings, settings=None, notify=True):
    s = settings
    st = con.execute("SELECT * FROM alert_state WHERE building_id=?", (b["id"],)).fetchone()
    if st is None:
        con.execute("INSERT INTO alert_state (building_id) VALUES (?)", (b["id"],))
        st = con.execute("SELECT * FROM alert_state WHERE building_id=?", (b["id"],)).fetchone()
    level = st["current_level"]
    raw_hist = json.loads(st["recent_raw"])
    clear_hist = json.loads(st["recent_clear"])
    alert_id = st["open_alert_id"]
    n = cfg["persistence_readings"]
    scenario = _active_scenario(con)
    for r in readings:
        raw, rule = _levels(r, cfg, s)
        clear, _ = _levels(r, cfg, s, shift=cfg["clear_margin"])
        raw_hist = (raw_hist + [raw])[-n:]
        clear_hist = (clear_hist + [clear])[-n:]
        new = level
        if len(raw_hist) == n and min(raw_hist) > level:
            new = min(raw_hist)
        elif len(clear_hist) == n and max(clear_hist) < level:
            new = max(clear_hist)
        if new != level:
            if level == 0:
                trig = _trigger(r, b, cfg, new, rule, s)
                cur = con.execute(
                    "INSERT INTO alerts (building_id,status,current_level,max_level,opened_ts,last_ts,peak_wbgt_est,trigger,red_since_ts,"
                    "workflow,severity,rule,source_class,scenario_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (b["id"], "open", new, new, r["ts"], r["ts"], r["wbgt_est"], json.dumps(trig), r["ts"] if new == 3 else None,
                     "open", SEVERITY[new], rule, "SIMULATED EVENT", scenario))
                alert_id = cur.lastrowid
                _event(con, alert_id, r["ts"], "opened", f"Alert opened: {SEVERITY[new].capitalize()} ({rule.replace('_', ' ')} rule)")
                if notify and new >= 2:
                    admins, managers = _people_for_building(con, b["id"])
                    _notify(con, admins + managers, r["ts"], "alert", SEVERITY[new], f"{SEVERITY[new].capitalize()} heat alert · {b['id']}",
                            trig["explanation"], f"/heatalert?alert={alert_id}")
            elif new == 0:
                con.execute("UPDATE alerts SET status='closed', current_level=0, closed_ts=?, last_ts=?, red_since_ts=NULL WHERE id=?",
                            (r["ts"], r["ts"], alert_id))
                _event(con, alert_id, r["ts"], "condition_cleared", "Heat condition back to normal for the required time")
                alert_id = None
            else:
                raised = new > level
                a = con.execute("SELECT workflow, max_level FROM alerts WHERE id=?", (alert_id,)).fetchone()
                # `severity` is the PEAK severity of the episode (what the alert "is"); the current
                # severity is derived from current_level.
                params = [new, new, SEVERITY[max(new, a["max_level"])], r["ts"], new, r["ts"]]
                sql = ("UPDATE alerts SET current_level=?, max_level=MAX(max_level,?), severity=?, last_ts=?, "
                       "red_since_ts=CASE WHEN ?=3 THEN COALESCE(red_since_ts, ?) ELSE NULL END")
                if raised:
                    sql += ", trigger=?, rule=?"
                    params += [json.dumps(_trigger(r, b, cfg, new, rule, s)), rule]
                con.execute(sql + " WHERE id=?", (*params, alert_id))
                _event(con, alert_id, r["ts"], "level_raised" if raised else "level_lowered",
                       f"Severity {'raised' if raised else 'lowered'} from {SEVERITY[level]} to {SEVERITY[new]}")
                if raised and a and a["workflow"] == "resolved":
                    con.execute("UPDATE alerts SET workflow='reopened' WHERE id=?", (alert_id,))
                    _event(con, alert_id, r["ts"], "reopened", "Reopened automatically", reason="Severity increased after the alert was resolved")
                if raised and notify and new == 3:
                    admins, managers = _people_for_building(con, b["id"])
                    _notify(con, admins + managers, r["ts"], "alert", "critical", f"Critical heat alert · {b['id']}",
                            "Severity raised to Critical.", f"/heatalert?alert={alert_id}")
            level = new
        if alert_id is not None:
            con.execute("UPDATE alerts SET last_ts=?, peak_wbgt_est=MAX(peak_wbgt_est, ?) WHERE id=?",
                        (r["ts"], r["wbgt_est"], alert_id))
            a = con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
            if (a["current_level"] == 3 and not a["escalated"] and a["acknowledged_level"] < 3 and a["red_since_ts"]
                    and a["workflow"] in ("open", "reopened")
                    and parse_ts(r["ts"]) - parse_ts(a["red_since_ts"]) >= timedelta(hours=cfg["escalate_after_hours"])):
                con.execute("UPDATE alerts SET escalated=1, escalated_ts=?, workflow='escalated' WHERE id=?", (r["ts"], alert_id))
                _event(con, alert_id, r["ts"], "escalated",
                       "Critical alert not acknowledged in time: escalated to site safety officer "
                       "(in-app notification only; no email or SMS is sent)", reason="Not acknowledged in time")
                if notify:
                    admins, _ = _people_for_building(con, b["id"])
                    _notify(con, admins, r["ts"], "escalation", "critical", f"Escalated · {b['id']}",
                            "A Critical alert was not acknowledged in time.", f"/heatalert?alert={alert_id}")
    con.execute("UPDATE alert_state SET current_level=?, recent_raw=?, recent_clear=?, open_alert_id=? WHERE building_id=?",
                (level, json.dumps(raw_hist), json.dumps(clear_hist), alert_id, b["id"]))


# ------------------------------------------------------------------ outdoor advisories
def _process_advisory(con, estate_id, rows, s, persistence=2, notify=True):
    st = con.execute("SELECT * FROM advisory_state WHERE estate_id=?", (estate_id,)).fetchone()
    if st is None:
        con.execute("INSERT INTO advisory_state (estate_id) VALUES (?)", (estate_id,))
        st = con.execute("SELECT * FROM advisory_state WHERE estate_id=?", (estate_id,)).fetchone()
    level, adv = st["level"], st["open_id"]
    raw_h, clear_h = json.loads(st["recent_raw"]), json.loads(st["recent_clear"])

    def lv(t):
        return 2 if t >= s["outdoor_medium_c"] else 1 if t >= s["outdoor_low_c"] else 0
    scenario = _active_scenario(con)
    for w in rows:
        raw_h = (raw_h + [lv(w["t_out"])])[-persistence:]
        clear_h = (clear_h + [lv(w["t_out"] + 0.5)])[-persistence:]
        new = level
        if len(raw_h) == persistence and min(raw_h) > level:
            new = min(raw_h)
        elif len(clear_h) == persistence and max(clear_h) < level:
            new = max(clear_h)
        if new != level:
            sev = {1: "low", 2: "medium"}.get(new)
            if level == 0:
                thr = s["outdoor_low_c"] if new == 1 else s["outdoor_medium_c"]
                trig = {"ts": w["ts"], "value": w["t_out"], "threshold": thr, "rule": "outdoor_temp",
                        "explanation": f"Outdoor air temperature {w['t_out']:.1f} °C has been at or above {thr:.1f} °C for "
                                       f"{persistence} hours. Source: {w['provenance']}.", "provenance": w["provenance"]}
                cur = con.execute("INSERT INTO advisories (estate_id,status,level,max_level,severity,opened_ts,last_ts,peak_t_out,trigger,source_class,scenario_id) "
                                  "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (estate_id, "open", new, new, sev, w["ts"], w["ts"], w["t_out"],
                                                                     json.dumps(trig), "SIMULATED EVENT", scenario))
                adv = cur.lastrowid
                if notify and new == 2:
                    admins = [r[0] for r in con.execute("SELECT id FROM users WHERE role='admin' AND is_active=1")]
                    _notify(con, admins, w["ts"], "advisory", "medium", "Outdoor heat advisory", trig["explanation"], "/heatalert")
            elif new == 0:
                con.execute("UPDATE advisories SET status='closed', level=0, closed_ts=?, last_ts=? WHERE id=?", (w["ts"], w["ts"], adv))
                adv = None
            else:
                con.execute("UPDATE advisories SET level=?, max_level=MAX(max_level,?), severity=?, last_ts=? WHERE id=?",
                            (new, new, sev, w["ts"], adv))
            level = new
        if adv is not None:
            con.execute("UPDATE advisories SET last_ts=?, peak_t_out=MAX(peak_t_out, ?) WHERE id=?", (w["ts"], w["t_out"], adv))
    con.execute("UPDATE advisory_state SET level=?, recent_raw=?, recent_clear=?, open_id=? WHERE estate_id=?",
                (level, json.dumps(raw_h), json.dumps(clear_h), adv, estate_id))


def process_range(con, after_ts, upto_ts, notify=True):
    """Run the rules over readings with after_ts < ts <= upto_ts, for every active building."""
    cfg_all = get_config(con)
    s = get_settings(con)
    for b in con.execute("SELECT id, workload_class FROM buildings WHERE is_active=1 ORDER BY id").fetchall():
        rows = con.execute("SELECT * FROM readings WHERE building_id=? AND ts>? AND ts<=? ORDER BY ts",
                           (b["id"], after_ts, upto_ts)).fetchall()
        _process_building(con, dict(b), cfg_all[b["workload_class"]], [dict(r) for r in rows], s, notify)
    wx = [dict(r) for r in con.execute("SELECT * FROM weather WHERE estate_id='demo' AND ts>? AND ts<=? ORDER BY ts", (after_ts, upto_ts))]
    _process_advisory(con, "demo", wx, s, notify=notify)


def advance(hours: int):
    """Move the simulation clock forward and evaluate the new readings."""
    with connect() as con:
        s = con.execute("SELECT * FROM sim_state WHERE id=1").fetchone()
        old = s["cursor_ts"]
        new = min(parse_ts(old) + timedelta(hours=hours), parse_ts(s["end_ts"]))
        new_s = ts_str(new)
        before = con.execute("SELECT COALESCE(MAX(id),0) FROM alert_events").fetchone()[0]
        process_range(con, old, new_s)
        con.execute("UPDATE sim_state SET cursor_ts=? WHERE id=1", (new_s,))
        events = [dict(e) for e in con.execute(
            "SELECT e.*, a.building_id, a.severity FROM alert_events e JOIN alerts a ON a.id=e.alert_id WHERE e.id>? ORDER BY e.id", (before,))]
    return {"from_ts": old, "to_ts": new_s, "new_events": events}


def reset_and_replay_to_demo_start():
    """DEMO RESET: clear simulated alert history, rewind to the first hour, replay quietly to the demo start."""
    with connect() as con:
        # Work orders are business records and survive a demo reset; their link to a simulated
        # alert that no longer exists is removed (the work order text still names the building).
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='actions'").fetchone():
            con.execute("UPDATE actions SET alert_id=NULL WHERE alert_id IS NOT NULL")
        for t in ("alert_comments", "alert_events", "alerts", "alert_state", "advisories", "advisory_state"):
            con.execute(f"DELETE FROM {t}")
        con.execute("DELETE FROM notifications WHERE kind IN ('alert','escalation','advisory','assignment')")
        s = con.execute("SELECT * FROM sim_state WHERE id=1").fetchone()
        first = ts_str(parse_ts(s["start_ts"]) - timedelta(hours=1))
        process_range(con, first, s["demo_start_ts"], notify=False)
        # Alerts that opened AND cleared before the demo start are background history: mark them
        # resolved by the system so the inbox starts clean. Their full timelines are kept.
        reason = "Historical simulated alert: the heat condition cleared before the demo start time."
        for (aid, closed) in con.execute("SELECT id, closed_ts FROM alerts WHERE status='closed'").fetchall():
            con.execute("UPDATE alerts SET workflow='resolved', resolved_by='System (demo history)', resolved_at=?, resolution_reason=? WHERE id=?",
                        (closed, reason, aid))
            _event(con, aid, closed, "resolved", "Resolved automatically as demo history", None, reason)
        con.execute("UPDATE sim_state SET cursor_ts=? WHERE id=1", (s["demo_start_ts"],))


def close_for_archived_building(con, building_id, user, ts):
    """Archiving a building ends its active condition but keeps every alert record."""
    st = con.execute("SELECT open_alert_id FROM alert_state WHERE building_id=?", (building_id,)).fetchone()
    if st and st["open_alert_id"]:
        con.execute("UPDATE alerts SET status='closed', closed_ts=? WHERE id=?", (ts, st["open_alert_id"]))
        _event(con, st["open_alert_id"], ts, "condition_cleared", "Building archived: monitoring stopped", user, "Building archived")
    con.execute("DELETE FROM alert_state WHERE building_id=?", (building_id,))


# ------------------------------------------------------------------ queries
def alert_dict(con, a):
    d = dict(a)
    d["trigger"] = json.loads(d["trigger"])
    d["level_name"] = LEVEL_NAMES[d["current_level"]]
    d["max_level_name"] = LEVEL_NAMES[d["max_level"]]
    d["escalated"] = bool(d["escalated"])
    d["condition_active"] = d["status"] == "open"
    d["current_severity"] = SEVERITY[d["current_level"]] if d["status"] == "open" else None
    d["needs_acknowledgement"] = d["status"] == "open" and d["current_level"] > d["acknowledged_level"] and d["workflow"] != "resolved"
    act = con.execute("SELECT * FROM alert_actions WHERE level=?", (max(d["current_level"], 1) if d["status"] == "open" else d["max_level"],)).fetchone()
    d["recommended_actions"] = json.loads(act["actions"]) if act else []
    d["actions_note"] = act["source_note"] if act else None
    d["events"] = [dict(e) for e in con.execute("SELECT * FROM alert_events WHERE alert_id=? ORDER BY id", (d["id"],))]
    d["comments"] = [dict(c) for c in con.execute("SELECT * FROM alert_comments WHERE alert_id=? ORDER BY id", (d["id"],))]
    if d.get("assigned_to"):
        u = con.execute("SELECT id, name, email FROM users WHERE id=?", (d["assigned_to"],)).fetchone()
        d["assignee"] = dict(u) if u else None
    else:
        d["assignee"] = None
    b = con.execute("SELECT name, is_active FROM buildings WHERE id=?", (d["building_id"],)).fetchone()
    d["building_name"] = b["name"] if b else d["building_id"]
    d["building_archived"] = bool(b and not b["is_active"])
    return d


def list_alerts(status=None, building_id=None, building_ids=None, workflow=None, severity=None, q=None, limit=500):
    sql, args = "SELECT * FROM alerts WHERE 1=1", []
    if building_ids is not None:
        sql += f" AND building_id IN ({','.join('?' * len(building_ids)) or 'NULL'})"
        args += list(building_ids)
    if severity:   # active alerts: severity now; others: peak severity of the episode
        lvl = {"medium": 1, "high": 2, "critical": 3}[severity]
        sql += " AND ((status='open' AND current_level=?) OR (status!='open' AND severity=?))"
        args += [lvl, severity]
    for col, val in (("status", status), ("building_id", building_id)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    if workflow == "unresolved":
        sql += " AND workflow!='resolved'"
    elif workflow:
        sql += " AND workflow=?"
        args.append(workflow)
    if q:
        sql += " AND (building_id LIKE ? OR CAST(id AS TEXT)=? OR trigger LIKE ?)"
        args += [f"%{q}%", q.lstrip("#A-a-"), f"%{q}%"]
    sql += " ORDER BY (status='open') DESC, current_level DESC, opened_ts DESC LIMIT ?"
    args.append(limit)
    with connect() as con:
        return [alert_dict(con, a) for a in con.execute(sql, args).fetchall()]


def summary(building_ids=None):
    where, args = "", []
    if building_ids is not None:
        where = f" AND building_id IN ({','.join('?' * len(building_ids)) or 'NULL'})"
        args = list(building_ids)
    with connect() as con:
        def c(cond):
            return con.execute(f"SELECT COUNT(*) FROM alerts WHERE {cond}{where}", args).fetchone()[0]
        out = {"active": c("status='open'"), "unresolved": c("workflow!='resolved'"),
               "needs_acknowledgement": c("status='open' AND current_level>acknowledged_level AND workflow!='resolved'"),
               "escalated": c("workflow='escalated'"), "resolved": c("workflow='resolved'"), "total": c("1=1")}
        for lvl, sev in ((1, "medium"), (2, "high"), (3, "critical")):
            out[f"active_{sev}"] = c(f"status='open' AND current_level={lvl}")   # severity right now
        adv = con.execute("SELECT * FROM advisories WHERE status='open' ORDER BY id DESC LIMIT 1").fetchone()
        out["outdoor_advisory"] = ({**dict(adv), "trigger": json.loads(adv["trigger"])} if adv else None)
    return out


def get_alert(alert_id):
    with connect() as con:
        a = con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
        return alert_dict(con, a) if a else None


def _cursor(con):
    return con.execute("SELECT cursor_ts FROM sim_state WHERE id=1").fetchone()[0]


def acknowledge(alert_id, by, user=None):
    with connect() as con:
        a = con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
        if a is None:
            return None
        if a["workflow"] == "resolved":
            raise ValueError("This alert is resolved. Reopen it first.")
        if a["status"] != "open":
            raise ValueError("Only alerts with an active heat condition can be acknowledged")
        cursor = _cursor(con)
        wf = a["workflow"] if a["workflow"] in ("assigned", "escalated") else "acknowledged"
        con.execute("UPDATE alerts SET acknowledged_level=?, acknowledged_by=?, acknowledged_ts=?, workflow=? WHERE id=?",
                    (a["current_level"], by, cursor, wf, alert_id))
        _event(con, alert_id, cursor, "acknowledged", f"Acknowledged by {by} at {SEVERITY[a['current_level']]}", user)
        return alert_dict(con, con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone())


def transition(alert_id, action, user, reason=None, assignee_id=None):
    """assign / escalate / resolve / reopen with who, when and why."""
    from app.services.auth import iso, now_utc
    with connect() as con:
        a = con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
        if a is None:
            return None
        cursor = _cursor(con)
        if action == "assign":
            u = con.execute("SELECT * FROM users WHERE id=? AND is_active=1", (assignee_id,)).fetchone()
            if u is None:
                raise ValueError("Choose an active user to assign to.")
            if u["role"] != "admin" and not con.execute("SELECT 1 FROM building_assignments WHERE user_id=? AND building_id=?",
                                                        (u["id"], a["building_id"])).fetchone():
                raise ValueError(f"{u['name']} is not assigned to {a['building_id']}. Assign the building to them first.")
            if a["workflow"] == "resolved":
                raise ValueError("This alert is resolved. Reopen it first.")
            con.execute("UPDATE alerts SET workflow='assigned', assigned_to=?, assigned_at=? WHERE id=?", (u["id"], cursor, alert_id))
            _event(con, alert_id, cursor, "assigned", f"Assigned to {u['name']}", user, reason)
            _notify(con, [u["id"]], cursor, "assignment", a["severity"], f"Alert #{alert_id} assigned to you",
                    f"{a['building_id']} · {a['severity']}" + (f" · {reason}" if reason else ""), f"/heatalert?alert={alert_id}")
        elif action == "escalate":
            if a["workflow"] == "resolved":
                raise ValueError("This alert is resolved. Reopen it first.")
            con.execute("UPDATE alerts SET workflow='escalated', escalated=1, escalated_ts=COALESCE(escalated_ts, ?) WHERE id=?", (cursor, alert_id))
            _event(con, alert_id, cursor, "escalated", f"Escalated by {user['name']} (in-app only)", user, reason)
            admins = [r[0] for r in con.execute("SELECT id FROM users WHERE role='admin' AND is_active=1")]
            _notify(con, admins, cursor, "escalation", a["severity"], f"Escalated · {a['building_id']}", reason, f"/heatalert?alert={alert_id}")
        elif action == "resolve":
            if a["workflow"] == "resolved":
                raise ValueError("Already resolved.")
            con.execute("UPDATE alerts SET workflow='resolved', resolved_by=?, resolved_at=?, resolution_reason=? WHERE id=?",
                        (user["name"], cursor, reason, alert_id))
            note = "" if a["status"] == "closed" else " (heat condition still active: a new severity increase will reopen it)"
            _event(con, alert_id, cursor, "resolved", f"Resolved by {user['name']}{note}", user, reason)
        elif action == "reopen":
            if a["workflow"] != "resolved":
                raise ValueError("Only resolved alerts can be reopened.")
            con.execute("UPDATE alerts SET workflow='reopened', resolved_by=NULL, resolved_at=NULL WHERE id=?", (alert_id,))
            _event(con, alert_id, cursor, "reopened", f"Reopened by {user['name']}", user, reason)
        else:
            raise ValueError("Unknown action")
        con.execute("UPDATE alerts SET last_ts=last_ts WHERE id=?", (alert_id,))
        _ = iso(now_utc())
        return alert_dict(con, con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone())


def comment(alert_id, user, body):
    from app.services.auth import iso, now_utc
    with connect() as con:
        if con.execute("SELECT 1 FROM alerts WHERE id=?", (alert_id,)).fetchone() is None:
            return None
        con.execute("INSERT INTO alert_comments (alert_id, ts, sim_ts, user_id, user_name, user_email, body) VALUES (?,?,?,?,?,?,?)",
                    (alert_id, iso(now_utc()), _cursor(con), user["id"], user["name"], user["email"], body))
        return alert_dict(con, con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone())


def current_level(con, building_id):
    st = con.execute("SELECT current_level FROM alert_state WHERE building_id=?", (building_id,)).fetchone()
    return st["current_level"] if st else 0


def update_config(workload_class, values):
    """New thresholds apply to readings from now on. Past alerts are kept unchanged."""
    with connect() as con:
        if con.execute("SELECT 1 FROM alert_config WHERE workload_class=?", (workload_class,)).fetchone() is None:
            return None
        sets = ", ".join(f"{k}=?" for k in values)
        con.execute(f"UPDATE alert_config SET {sets}, source_note=? WHERE workload_class=?",
                    (*values.values(), "Changed by user in Settings (demo).", workload_class))
        return get_config(con)[workload_class]


def update_settings(values):
    with connect() as con:
        for k, v in values.items():
            con.execute("INSERT INTO app_settings (key, value, note) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (k, str(v), DEFAULT_SETTINGS[k][1]))
        return get_settings(con)
