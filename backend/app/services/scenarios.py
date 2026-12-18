"""Demo Scenario Controller (Admin only).

A scenario changes the SIMULATED weather from the current simulated time onward (and optionally
simulates an equipment problem), re-runs the thermal model and lets the normal alert engine react
as the clock moves. Nothing here is real: every value written is labelled
"SIMULATED scenario #N" and the UI shows a SIMULATED banner while a scenario is active.

Stop  = the world after the current simulated time goes back to the no-scenario baseline
        (what already happened stays in history, labelled).
Reset = Demo reset: the whole simulated world returns to the baseline and the clock rewinds.
"""
import json
import math
from datetime import timedelta

import numpy as np

from app.db import connect, parse_ts, ts_str
from app.services import heatalert, simrun
from app.thermal import weather as wgen

CATALOGUE = {
    "normal": {"label": "Normal conditions", "summary": "The same season without the heatwave (17-21 March).",
               "what_to_watch": "Few or no alerts; compare against the heatwave to see what the alert engine responds to."},
    "rising": {"label": "Rising temperature", "summary": "Outdoor air warms by 0.5 °C per day, up to +3 °C.",
               "what_to_watch": "Alerts start in the worst sheds (dark metal roofs, low ventilation) days before the rest."},
    "heatwave": {"label": "Heatwave", "summary": "Daily highs +4 °C and lows +1.5 °C for the chosen duration.",
                 "what_to_watch": "Several sheds reach High; the outdoor advisory opens; HeatDiagnose shows roof gain."},
    "high_risk_building": {"label": "High-risk building", "summary": "Heatwave plus a ventilation failure in one shed (default B-12: air changes drop to 1.5 per hour).",
                           "what_to_watch": "The failed shed goes Critical and escalates if nobody acknowledges it within an hour."},
    "critical": {"label": "Critical heat event", "summary": "Highs +6 °C, more humid air, B-12 ventilation failure and 30% more machine heat everywhere.",
                 "what_to_watch": "Many Critical alerts, escalations and notifications. Use it to demo the full alert workflow."},
    "custom": {"label": "Custom", "summary": "Choose the temperature, humidity and sunlight changes, the duration and an optional equipment problem.",
               "what_to_watch": "Anything you configure."},
}
DEFAULT_HOURS = 120


class ScenarioError(ValueError):
    def __init__(self, msg, status=409):
        super().__init__(msg)
        self.status = status


def _es(t):
    return 6.112 * np.exp(17.62 * t / (243.12 + t))


def _dew(t, rh):
    a = np.log(np.clip(rh, 1, 100) / 100) + 17.62 * t / (243.12 + t)
    return 243.12 * a / (17.62 - a)


def _shape(hod):
    """0 at ~02:00, 1 at 14:00: same diurnal shape as the weather generator."""
    return (math.cos(2 * math.pi * (hod - 14) / 24) + 1) / 2


def _plan(kind, p, active_ids):
    """Return (delta_fn(k, hod) -> (dT, dDew, solar_factor), overrides, description)."""
    bid = p.get("building_id") or "B-12"
    if kind in ("high_risk_building", "critical", "custom") and p.get("building_id") and bid not in active_ids:
        raise ScenarioError(f"{bid} is not an active building.", 422)
    ov = {}
    if kind == "normal":
        return None, ov
    if kind == "rising":
        return (lambda k, hod: (min(3.0, 0.5 * k / 24), 0.0, 1.0)), ov
    if kind == "heatwave":
        return (lambda k, hod: (1.5 + 2.5 * _shape(hod), 0.0, 1.0)), ov
    if kind == "high_risk_building":
        if bid in active_ids:
            ov[bid] = {"ach": 1.5}
        return (lambda k, hod: (1.5 + 2.5 * _shape(hod), 0.0, 1.0)), ov
    if kind == "critical":
        from app.db import row_to_building
        for b in active_ids:
            ov[b] = {"machine_w_m2": active_ids[b]["machine_w_m2"] * 1.3}
        if bid in active_ids:
            ov[bid]["ach"] = 1.5
        return (lambda k, hod: (2.0 + 4.0 * _shape(hod), 1.0, 1.0)), ov
    if kind == "custom":
        dt, dd, sf = p.get("temp_offset_c", 0.0), p.get("dewpoint_offset_c", 0.0), p.get("solar_factor", 1.0)
        if p.get("building_id") and (p.get("ach") is not None or p.get("machine_factor") is not None):
            o = {}
            if p.get("ach") is not None:
                o["ach"] = p["ach"]
            if p.get("machine_factor") is not None:
                o["machine_w_m2"] = active_ids[bid]["machine_w_m2"] * p["machine_factor"]
            ov[bid] = o
        return (lambda k, hod: (dt, dd, sf)), ov
    raise ScenarioError(f"Unknown scenario '{kind}'", 422)


def active():
    with connect() as con:
        return simrun.active_scenario(con)


def catalogue():
    with connect() as con:
        runs = [dict(r) for r in con.execute("SELECT * FROM scenario_runs ORDER BY id DESC LIMIT 20")]
        act = simrun.active_scenario(con)
        cur = simrun.cursor(con)
    for r in runs:
        r["params"] = json.loads(r["params"])
    return {"scenarios": [{"id": k, **v} for k, v in CATALOGUE.items()], "active": act, "runs": runs, "cursor_ts": cur,
            "label": "SIMULATED: scenarios change synthetic weather and model inputs only."}


def start(kind, params, user):
    if kind not in CATALOGUE:
        raise ScenarioError(f"Unknown scenario '{kind}'", 422)
    from app.services.auth import iso, now_utc
    with connect() as con:
        if simrun.active_scenario(con):
            raise ScenarioError("A scenario is already running. Stop it first.")
        sim = con.execute("SELECT * FROM sim_state WHERE id=1").fetchone()
        cur = sim["cursor_ts"]
        if cur >= sim["end_ts"]:
            raise ScenarioError("The simulated month has ended. Reset the demo first.")
        hours = int(params.get("duration_hours") or DEFAULT_HOURS)
        end = min(parse_ts(cur) + timedelta(hours=hours), parse_ts(sim["end_ts"]))
        end_s = ts_str(end)
        active_rows = {r["id"]: dict(r) for r in con.execute("SELECT * FROM buildings WHERE is_active=1 ORDER BY id")}
        fn, overrides = _plan(kind, params, active_rows)
        label = CATALOGUE[kind]["label"]
        stored = {**params, "duration_hours": hours, "overrides": overrides}
        run_id = con.execute("INSERT INTO scenario_runs (kind, label, params, started_by, started_at, start_sim_ts, end_sim_ts, status) "
                             "VALUES (?,?,?,?,?,?,?, 'active')",
                             (kind, label, json.dumps(stored), user["email"], iso(now_utc()), cur, end_s)).lastrowid
        prov = simrun.scenario_provenance(run_id, label)
        wprov = f"SIMULATED scenario #{run_id} weather ({label}): synthetic baseline modified, not observed weather"
        base = [dict(r) for r in con.execute("SELECT * FROM weather_baseline WHERE estate_id='demo' AND ts>? AND ts<=? ORDER BY ts", (cur, end_s))]
        if kind == "normal":
            g = wgen.generate(heatwave=False)
            idx = {ts_str(t): i for i, t in enumerate(g["ts"])}
        rows = []
        for w in base:
            if kind == "normal":
                i = idx[w["ts"]]
                t, rh, ghi = float(g["t_out"][i]), float(g["rh_out"][i]), float(g["ghi"][i])
            else:
                ts = parse_ts(w["ts"])
                k = (ts - parse_ts(cur)) / timedelta(hours=1)
                dt, dd, sf = fn(k, ts.hour)
                ramp = min(1.0, k / 6)
                t = w["t_out"] + dt * ramp
                dew = float(_dew(w["t_out"], w["rh_out"])) + dd * ramp
                rh = float(np.clip(100 * _es(dew) / _es(t), 20, 100))
                ghi = min(1100.0, w["ghi"] * (1 + (sf - 1) * ramp))
            rows.append((round(t, 2), round(rh, 1), round(ghi, 1), wprov, w["ts"]))
        con.executemany("UPDATE weather SET t_out=?, rh_out=?, ghi=?, provenance=? WHERE estate_id='demo' AND ts=?", rows)
        simrun.resimulate(con, list(active_rows), cur, which=("live",), overrides=overrides, provenance=prov)
        return simrun.active_scenario(con)


def stop(user, status="stopped"):
    from app.services.auth import iso, now_utc
    with connect() as con:
        sc = simrun.active_scenario(con)
        if not sc:
            raise ScenarioError("No scenario is running.")
        cur = simrun.cursor(con)
        _restore_after(con, cur)
        params = {**sc["params"], "stopped_sim_ts": cur}
        con.execute("UPDATE scenario_runs SET status=?, stopped_at=?, params=? WHERE id=?",
                    (status, iso(now_utc()), json.dumps(params), sc["id"]))
        return {"stopped": sc["id"], "restored_after": cur}


def _restore_after(con, ts):
    con.execute("DELETE FROM weather WHERE ts>?", (ts,))
    con.execute("INSERT INTO weather SELECT * FROM weather_baseline WHERE ts>?", (ts,))
    con.execute("DELETE FROM readings WHERE ts>?", (ts,))
    con.execute("INSERT INTO readings SELECT * FROM readings_baseline WHERE ts>?", (ts,))


def reset_world():
    """Used by Demo reset: stop any scenario and restore the entire simulated world."""
    from app.services.auth import iso, now_utc
    with connect() as con:
        con.execute("UPDATE scenario_runs SET status='reset', stopped_at=? WHERE status='active'", (iso(now_utc()),))
        con.execute("DELETE FROM weather")
        con.execute("INSERT INTO weather SELECT * FROM weather_baseline")
        con.execute("DELETE FROM readings")
        con.execute("INSERT INTO readings SELECT * FROM readings_baseline")
        # Measures installed through HeatAction stay installed: re-run those buildings from the demo start
        fitted = [r[0] for r in con.execute("SELECT id FROM buildings WHERE retrofits!='[]'")]
        if fitted:
            start = con.execute("SELECT demo_start_ts FROM sim_state WHERE id=1").fetchone()[0]
            simrun.resimulate(con, fitted, start, overrides={}, provenance=None)


def compare(run_id):
    """Scenario vs. no-scenario baseline over the scenario window, using the same alert thresholds."""
    with connect() as con:
        r = con.execute("SELECT * FROM scenario_runs WHERE id=?", (run_id,)).fetchone()
        if r is None:
            return None
        p = json.loads(r["params"])
        a, b = r["start_sim_ts"], min(r["end_sim_ts"], p.get("stopped_sim_ts") or r["end_sim_ts"])
        if r["status"] == "reset":
            return {"run_id": run_id, "available": False, "reason": "The demo was reset after this run, so its values were cleared."}
        cfg, s = heatalert.get_config(con), heatalert.get_settings(con)
        bl = con.execute("SELECT id, name, workload_class FROM buildings WHERE is_active=1 ORDER BY id").fetchall()
        per, series = [], {}
        for bd in bl:
            row = {"building_id": bd["id"], "name": bd["name"]}
            for copy, table in (("baseline", "readings_baseline"), ("scenario", "readings")):
                rs = [dict(x) for x in con.execute(f"SELECT * FROM {table} WHERE building_id=? AND ts>? AND ts<=? ORDER BY ts", (bd["id"], a, b))]
                lv = [heatalert._levels(x, cfg[bd["workload_class"]], s)[0] for x in rs]
                row[copy] = {"peak_wbgt": max((x["wbgt_est"] for x in rs), default=None),
                             "peak_t_in": max((x["t_in"] for x in rs), default=None),
                             "hours_high_or_worse": sum(1 for v in lv if v >= 2), "hours_critical": sum(1 for v in lv if v == 3)}
                for x in rs:
                    series.setdefault(x["ts"], {}).setdefault(copy, []).append(x["wbgt_est"])
            per.append(row)
        wx = {}
        for copy, table in (("baseline", "weather_baseline"), ("scenario", "weather")):
            for x in con.execute(f"SELECT ts, t_out FROM {table} WHERE ts>? AND ts<=? ORDER BY ts", (a, b)):
                wx.setdefault(x["ts"], {})[copy] = x["t_out"]
        hourly = [{"ts": t, "baseline_wbgt_mean": round(sum(v["baseline"]) / len(v["baseline"]), 2) if v.get("baseline") else None,
                   "scenario_wbgt_mean": round(sum(v["scenario"]) / len(v["scenario"]), 2) if v.get("scenario") else None,
                   "baseline_t_out": wx.get(t, {}).get("baseline"), "scenario_t_out": wx.get(t, {}).get("scenario")}
                  for t, v in sorted(series.items())]
        return {"run_id": run_id, "available": True, "kind": r["kind"], "label": r["label"], "status": r["status"],
                "window": [a, b], "buildings": per, "hourly": hourly,
                "note": "Both columns are SIMULATED model estimates. 'Hours High or worse' counts hours at or above the High threshold "
                        "before the 2-reading persistence rule, so it is an upper bound on alert time."}


def preview_heatwave(building_ids, peak_extra_c=4.0, night_extra_c=1.5):
    """READ-ONLY what-if: the same heatwave shape as the 'heatwave' scenario (daily highs +peak_extra_c,
    lows +night_extra_c, same dewpoint) applied to the HeatFix reference month, for the given buildings.
    Nothing is written to the database and no scenario is started."""
    from app.services import heatfix, heatalert
    from app.thermal import model as physics
    with connect() as con:
        bs = [heatfix.get_building(con, b) for b in building_ids]
        bs = [b for b in bs if b is not None]
        if not bs:
            raise ScenarioError("No buildings to preview", 422)
        w = heatfix.reference_weather(con)
        cfgs = heatalert.get_config(con)
        s = heatalert.get_settings(con)
    hot = dict(w)
    t = np.asarray(w["t_out"], float)
    hod = np.array([x.hour for x in w["ts"]])
    shape = np.array([_shape(h) for h in hod])
    dt = night_extra_c + (peak_extra_c - night_extra_c) * shape
    dew = _dew(t, np.asarray(w["rh_out"], float))
    t2 = t + dt
    hot["t_out"] = t2
    hot["rh_out"] = np.clip(100 * _es(dew) / _es(t2), 20, 100)
    skip = wgen.SPINUP_DAYS * 24
    base = physics.simulate(bs, w)
    wave = physics.simulate(bs, hot)
    ts = w["ts"][skip:]
    out = []
    for j, b in enumerate(bs):
        cfg = cfgs[b["workload_class"]]
        mb = heatfix.metrics({k: v[skip:] for k, v in base.items()}, j, ts, b, cfg, s)
        mw = heatfix.metrics({k: v[skip:] for k, v in wave.items()}, j, ts, b, cfg, s)
        keys = ("shift_mean_wbgt", "peak_wbgt", "peak_t_in", "shift_hours_high_or_worse", "shift_hours_critical", "worker_hours_high_or_worse")
        out.append({"building_id": b["id"], "name": b["name"], "workers": b["workers"], "roof": b["roof_type"], "ach": b["ach"],
                    "reference": {k: mb[k] for k in keys}, "heatwave": {k: mw[k] for k in keys}})
    out.sort(key=lambda r: (-r["heatwave"]["worker_hours_high_or_worse"], -r["heatwave"]["shift_mean_wbgt"]))
    return {"buildings": out, "assumption": f"Outdoor air +{night_extra_c:g} °C at night rising to +{peak_extra_c:g} °C at 14:00 on every day of the "
                                           "reference month, same dewpoint (so humidity falls slightly), same sunlight.",
            "reference_period": f"{ts[0]:%Y-%m-%d} to {ts[-1]:%Y-%m-%d} (synthetic hot-season month)",
            "data_class": "SIMULATED WHAT-IF (physics model on modified synthetic weather; nothing in the app was changed)"}
