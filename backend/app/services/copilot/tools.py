"""Copilot tools: thin wrappers around the same functions the app's API uses, run with the
signed-in user's permissions. Every tool returns compact JSON, a one-line summary and a link to
the page where the user can see the full result. Tools never change data, except that
propose_work_order returns a PROPOSAL the user must confirm in the UI.
"""
import re

from fastapi import HTTPException

from app.api import buildings as buildings_api
from app.data.interventions import BY_ID, CATALOGUE
from app.db import connect
from app.services import actions, budget, heatalert, heatdiagnose, heatfix, roi, satellite, simrun
from app.services import weather as weather_svc
from app.services.auth import check_building

MEASURE_IDS = [m["id"] for m in CATALOGUE if m["modelled"]]
LEVEL_LABEL = {0: "Normal", 1: "Caution", 2: "Elevated", 3: "Severe"}


def inr(v):
    """₹ with Indian digit grouping (₹23,32,095)."""
    n, neg = str(int(round(abs(v)))), v < 0
    if len(n) > 3:
        head, tail = n[:-3], n[-3:]
        n = ",".join([head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1]) + "," + tail
    return f"{'−' if neg else ''}₹{n}"


class ToolError(Exception):
    pass


def _bid(user, bid):
    bid = (bid or "").strip().upper()
    if not re.match(r"^[A-Z]{1,4}-\d{2,4}$", bid):
        raise ToolError(f"'{bid}' is not a building ID")
    try:
        check_building(user, bid)
    except HTTPException as e:
        raise ToolError("You do not have access to that building" if e.status_code == 403 else str(e.detail))
    with connect() as con:
        r = con.execute("SELECT is_active FROM buildings WHERE id=?", (bid,)).fetchone()
    if r is None:
        raise ToolError(f"Building {bid} does not exist")
    if not r["is_active"]:
        raise ToolError(f"{bid} is archived")
    return bid


def _measures(ms):
    bad = [m for m in ms or [] if m not in MEASURE_IDS]
    if bad:
        raise ToolError(f"Unknown or unmodelled measure(s): {', '.join(bad)}. Use: {', '.join(MEASURE_IDS)}")
    if not ms:
        raise ToolError("Give at least one measure")
    return list(ms)


def estate_overview(user):
    bs = buildings_api.list_buildings(estate_id="demo", user=user)
    scope = None if user["role"] == "admin" else user["building_ids"]
    s = heatalert.summary(scope)
    with connect() as con:
        sc = simrun.active_scenario(con)
        cur = simrun.cursor(con)
        peak = {r[0]: r[1] for r in con.execute(
            "SELECT building_id, MAX(wbgt_est) FROM readings WHERE ts<=? AND ts>strftime('%Y-%m-%dT%H:%M', ?, '-24 hours') GROUP BY building_id", (cur, cur))}
    # rank by the last 24 h peak (at 06:00 every shed is cool, so "now" alone says little)
    hot = sorted(bs, key=lambda b: (-(peak.get(b["id"]) or 0), -(b["current"]["reading"] or {}).get("wbgt_est", 0)))[:5]
    counts = {LEVEL_LABEL[i]: sum(1 for b in bs if b["current"]["level"] == i) for i in range(4)}
    data = {"plant_clock": cur, "buildings": len(bs), "levels_now": counts,
            "ranking_basis": "highest WBGT estimate in the last 24 simulated hours",
            "hottest_now": [{"id": b["id"], "name": b["name"], "wbgt_est": (b["current"]["reading"] or {}).get("wbgt_est"),
                             "peak_24h_wbgt_est": round(peak[b["id"]], 2) if peak.get(b["id"]) is not None else None,
                             "level": LEVEL_LABEL[b["current"]["level"]], "today_peak_wbgt_est": b["current"].get("today_peak_wbgt_est")} for b in hot],
            "alerts": {k: s[k] for k in ("active", "needs_acknowledgement", "escalated", "active_critical", "active_high")},
            "work_orders": {k: v for k, v in actions.summary(scope).items() if k in ("open", "overdue", "awaiting_verification")},
            "scenario_running": sc["label"] if sc else None,
            "data_note": "Fictional estate; values are simulated model estimates, not measurements."}
    top = hot[0] if hot else None
    summ = f"{len(bs)} buildings, {s['active']} active alerts" + (f", hottest {top['id']}" if top else "")
    return data, summ, "/"


def list_alerts(user, status="open", severity=None, building_id=None):
    scope = None if user["role"] == "admin" else user["building_ids"]
    if building_id:
        building_id = _bid(user, building_id)
    rows = heatalert.list_alerts(status if status in ("open", "closed") else None, building_id, scope, None, severity, None, limit=15)
    data = [{"id": a["id"], "building": a["building_id"], "severity": a["severity"], "now": a.get("current_severity"),
             "workflow": a["workflow"], "opened": a["opened_ts"], "explanation": a["trigger"]["explanation"][:220]} for a in rows]
    return {"alerts": data, "label": "SIMULATED EVENTS"}, f"{len(data)} alerts", "/heatalert" + ("?status=open" if status == "open" else "")


def building_status(user, building_id):
    bid = _bid(user, building_id)
    b = buildings_api.get_building(bid, user=user)
    with connect() as con:
        a = con.execute("SELECT id, severity, workflow FROM alerts WHERE building_id=? AND status='open'", (bid,)).fetchone()
    r = b["current"]["reading"] or {}
    data = {"id": bid, "name": b["name"], "use": b["use_type"], "roof": b["roof_label"], "air_changes_per_hour": b["ach"],
            "machine_heat_w_m2": b["machine_w_m2"], "workers": b["workers"], "workload": b["workload_class"],
            "installed_measures": [BY_ID[m]["label"] for m in b.get("retrofits") or []],
            "now": {k: r.get(k) for k in ("ts", "t_in", "wbgt_est", "t_roof", "t_out", "rh_in")},
            "level": LEVEL_LABEL[b["current"]["level"]], "thresholds": b["current"]["thresholds"], "open_alert": dict(a) if a else None,
            "data_class": "SIMULATED (model estimate)"}
    return data, f"{bid}: {LEVEL_LABEL[b['current']['level']]}, WBGT est {r.get('wbgt_est')} °C", "/heatsense"


def diagnose_building(user, building_id):
    bid = _bid(user, building_id)
    d = heatdiagnose.diagnose(bid)
    causes = [{"cause": c["label"], "status": c["status"], "confidence": c["confidence"],
               "evidence": [f"{e['check']}: {e['value']} {e['unit'] if e['unit'] != 'attribute' else ''} ({'yes' if e['passed'] else 'no'})"
                            for e in c["evidence"]][:4]} for c in d["causes"]]
    likely = [c["cause"] for c in causes if c["status"] == "likely"]
    return ({"building": bid, "causes": causes, "missing_information": d["missing_information"][:4],
             "method": "Rule-based checks on simulated readings; likely causes, not certainties."},
            f"{bid}: likely {', '.join(likely) or 'no single cause'}", "/heatdiagnose")


def fix_options(user, building_id):
    bid = _bid(user, building_id)
    with connect() as con:
        opts = heatfix.options(con, heatfix.get_building(con, bid))
    data = [{"id": o["id"], "label": o["label"], "applicable": o["applicable"] and o["modelled"], "reason": o["reason"] or (None if o["modelled"] else "not modelled"),
             "capex_central": o["capex"]["central"], "capex_range": [o["capex"]["low"], o["capex"]["high"]]} for o in opts]
    return {"building": bid, "options": data, "costs": "HeatShed planning estimates, not quotes"}, f"{sum(1 for x in data if x['applicable'])} options for {bid}", f"/heatfix?building={bid}"


def simulate_fix(user, building_id, measures):
    bid, ms = _bid(user, building_id), _measures(measures)
    with connect() as con:
        try:
            r = heatfix.simulate(con, bid, ms, roi.get_assumptions(con)["t_ref_c"])
        except heatfix.FixError as e:
            raise ToolError(str(e))
    keys = ("shift_mean_wbgt", "peak_wbgt", "peak_t_in", "shift_hours_high_or_worse", "shift_hours_critical", "worker_hours_high_or_worse")
    data = {"building": bid, "measures": r["measure_labels"], "before": {k: r["baseline"][k] for k in keys},
            "after": {k: r["with_fix"][k] for k in keys}, "notes": r["notes"], "reference": r["reference_period"],
            "data_class": "SIMULATED ESTIMATE"}
    d = r["baseline"]["shift_mean_wbgt"] - r["with_fix"]["shift_mean_wbgt"]
    return data, f"{bid}: shift WBGT −{d:.1f} °C", f"/heatfix?building={bid}&m={','.join(ms)}"


def roi_estimate(user, building_id, measures, value_per_worker_shift=None):
    bid, ms = _bid(user, building_id), _measures(measures)
    over = {"value_per_worker_shift": value_per_worker_shift} if value_per_worker_shift else {}
    with connect() as con:
        try:
            a = roi.merge(con, over)
            sim = heatfix.simulate(con, bid, ms, a["t_ref_c"])
        except (heatfix.FixError, ValueError) as e:
            raise ToolError(str(e))
        ov = heatfix.cost_overrides(con)
        b = heatfix.get_building(con, bid)
        f = roi.evaluate(b, ms, sim["baseline"], sim["with_fix"], a, {m: heatfix.unit_cost(con, m, ov)[:3] for m in ms})
    data = {"building": bid, "measures": sim["measure_labels"], "capex": f["capex"], "capex_range": [f["capex_low"], f["capex_high"]],
            "npv": {k: f["cases"][k]["npv"] for k in ("low", "central", "high")},
            "payback_years": {k: f["cases"][k]["payback_years"] for k in ("low", "central", "high")},
            "break_even_value_per_worker_shift": f["break_even_value_per_worker_shift"],
            "value_per_worker_shift_used": a["value_per_worker_shift"], "electricity_net_per_year": f["energy_net_per_year"],
            "worker_hours_out_of_high_heat_per_year": f["annual_worker_hours_high_avoided"],
            "basis": "Productivity ~2%/°C (Somanathan et al. 2021) with a 1-3% HeatShed sensitivity range; costs are planning estimates."}
    return data, f"{bid}: NPV {inr(f['cases']['central']['npv'])} (central)", f"/heatroi?building={bid}&m={','.join(ms)}"


def optimise_budget(user, budget_inr, objective="exposure", max_measures=2, building_ids=None):
    if not (10000 <= budget_inr <= 100_000_000):
        raise ToolError("Budget must be between ₹10,000 and ₹10 crore")
    if objective not in budget.OBJECTIVES:
        objective = "exposure"
    with connect() as con:
        active = [r[0] for r in con.execute("SELECT id FROM buildings WHERE is_active=1 AND estate_id='demo' ORDER BY id")]
    ids = active if user["role"] == "admin" else [b for b in active if b in user["building_ids"]]
    if building_ids:
        want = [_bid(user, b) for b in building_ids]          # permission-checked, client hints are not trusted
        ids = [b for b in ids if b in want]
    if not ids:
        raise ToolError("No buildings you can access to optimise")
    r = budget.optimise(ids, float(budget_inr), objective, max(1, min(3, int(max_measures))), {}, user)
    data = {"run_id": r["run_id"], "budget": r["budget"], "goal": r["objective_label"], "spent": r["totals"]["capex"],
            "worker_hours_out_of_high_heat_per_year": r["totals"]["worker_hours_avoided"], "npv_total": r["totals"]["npv"],
            "vs_ranked_list": r["greedy"]["totals"]["objective_value"], "optimiser_value": r["totals"]["objective_value"],
            "picks": [{"building": p["building_id"], "measures": p["labels"], "measure_ids": p.get("measures", []), "capex": p["capex"], "why": p["why"][0]}
                      for p in r["selected"]],
            "remaining": round(r["budget"] - r["totals"]["capex"]), "buildings_considered": ids,
            "solver": f"{r['solver']} ({r['status']})",
            "assumptions": "Costs are HeatShed planning estimates (not quotes); benefits are simulated on the reference hot month. "
                           "NPV counts productivity and electricity once each (no double counting); see HeatROI for the full basis."}
    return data, f"{len(r['selected'])} buildings funded for {inr(r['totals']['capex'])}", "/budget"


def list_work_orders(user, status="open", building_id=None, overdue=False):
    scope = None if user["role"] == "admin" else user["building_ids"]
    if building_id:
        building_id = _bid(user, building_id)
    rows = actions.list_actions(scope, status, None, building_id, None, overdue, None)[:15]
    data = [{"id": a["id"], "building": a["building_id"], "title": a["title"], "status": a["status"], "priority": a["priority"],
             "due": a["due_date"], "overdue": a["overdue"], "assignee": (a["assignee"] or {}).get("name")} for a in rows]
    return {"work_orders": data, "plant_date": rows[0]["plant_date"] if rows else None}, f"{len(data)} work orders", "/heataction"


def propose_work_order(user, building_id, title=None, measures=None, priority="medium", due_date=None):
    bid = _bid(user, building_id)
    ms = _measures(measures) if measures else []
    if ms:
        with connect() as con:
            try:
                heatfix.validate(heatfix.get_building(con, bid), ms)
            except heatfix.FixError as e:
                raise ToolError(str(e))
    if priority not in actions.PRIORITIES:
        priority = "medium"
    if due_date and not re.match(r"^\d{4}-\d{2}-\d{2}$", due_date):
        due_date = None
    proposal = {"building_id": bid, "title": title or (f"Install {' + '.join(BY_ID[m]['label'].lower() for m in ms)}" if ms else "Heat controls"),
                "measures": ms, "priority": priority, "due_date": due_date}
    return ({"proposal": proposal, "needs_confirmation": True,
             "note": "Not created yet. The user must press Confirm in the Copilot panel."},
            f"Proposed work order for {bid} (awaiting your confirmation)", "/heataction")


def weather_kinfra(user):
    w = weather_svc.get_kinfra_weather("live")
    if not w["available"]:
        return {"available": False, "error": w.get("error"), "note": "Live weather is not available; no sample data is substituted."}, \
            "Live weather unavailable", "/heatforecast"
    data = {"available": True, "data_class": w["data_class"], "fetched_at": w["fetched_at"], "freshness": w["freshness"]["current"]["state"],
            "now": {k: w["current"].get(k) for k in ("time", "temperature_2m", "relative_humidity_2m", "apparent_temperature")},
            "next_days": [{k: d[k] for k in ("date", "t_max", "t_min", "class")} for d in w["daily"]]}
    return data, f"KINFRA {w['current']['temperature_2m']} °C ({data['freshness']})", "/heatforecast"


def satellite_summary(user):
    obs = satellite.list_observations()
    if not obs:
        return {"observations": 0}, "No satellite scene loaded", "/heatscan?site=kinfra"
    o = obs[0]
    data = {"date": o["acquisition_date"], "satellite": o["satellite"], "valid_pixels": o["valid_pixels"], "total_pixels": o["total_pixels"],
            "campus_pixels_valid": o["campus"].get("valid_pixels_touching"), "usable_for_campus": o["usable_for_campus"],
            "what_it_is": "Land-surface temperature at ~100 m. Not air or indoor temperature; never used for alerts."}
    return data, f"Landsat {o['acquisition_date']}: {'usable' if o['usable_for_campus'] else 'not usable'} for the campus", "/heatscan?site=kinfra"


# ------------------------------------------------------------------ tools added in the final pass

def temperature_history(user, building_id, hours=48):
    bid = _bid(user, building_id)
    hours = max(6, min(int(hours or 48), 240))
    with connect() as con:
        cur = simrun.cursor(con)
        rows = [dict(r) for r in con.execute("SELECT ts, t_in, wbgt_est, t_out, t_roof FROM (SELECT * FROM readings WHERE building_id=? AND ts<=? "
                                             "ORDER BY ts DESC LIMIT ?) ORDER BY ts", (bid, cur, hours))]
    if not rows:
        raise ToolError(f"No readings for {bid}")
    t_in, wb = [r["t_in"] for r in rows], [r["wbgt_est"] for r in rows]
    data = {"building": bid, "hours": len(rows), "from": rows[0]["ts"], "to": rows[-1]["ts"],
            "indoor_air": {"min": round(min(t_in), 1), "max": round(max(t_in), 1), "mean": round(sum(t_in) / len(t_in), 1)},
            "wbgt_est": {"max": round(max(wb), 1), "mean": round(sum(wb) / len(wb), 1)},
            "series": [{"ts": r["ts"], "t_in": round(r["t_in"], 1), "wbgt_est": round(r["wbgt_est"], 1), "t_out": round(r["t_out"], 1)} for r in rows],
            "data_class": "SIMULATED (physics model on synthetic weather), up to the plant clock"}
    return data, f"{bid}: indoor {data['indoor_air']['min']}–{data['indoor_air']['max']} °C over {len(rows)} h", f"/heatsense?building={bid}"


def simulate_heatwave(user, building_ids=None, peak_extra_c=4.0):
    from app.services import scenarios
    with connect() as con:
        active = [r[0] for r in con.execute("SELECT id FROM buildings WHERE is_active=1 AND estate_id='demo' ORDER BY id")]
    ids = active if user["role"] == "admin" else [b for b in active if b in user["building_ids"]]
    if building_ids:
        want = [_bid(user, b) for b in building_ids]
        ids = [b for b in ids if b in want]
    peak = float(peak_extra_c or 4.0)
    if not 1 <= peak <= 8:
        raise ToolError("Heatwave intensity must be between +1 and +8 °C")
    r = scenarios.preview_heatwave(ids, peak, min(1.5, peak / 2))
    top = r["buildings"][0]
    return r, f"Heatwave +{peak:g} °C: {top['building_id']} most exposed", "/scenarios"


def compare_fixes(user, building_id):
    """Each applicable measure on its own, simulated with the thermal model on the reference month."""
    bid = _bid(user, building_id)
    with connect() as con:
        b = heatfix.get_building(con, bid)
        opts = [o for o in heatfix.options(con, b) if o["applicable"] and o["modelled"]]
        if not opts:
            raise ToolError(f"No applicable measures left for {bid}")
        out, ts = heatfix.run_variants(con, [(b, [])] + [(b, [o["id"]]) for o in opts])
        cfg = heatalert.get_config(con)[b["workload_class"]]
        st = heatalert.get_settings(con)
    base = heatfix.metrics(out, 0, ts, b, cfg, st)
    rows = []
    for k, o in enumerate(opts, start=1):
        m = heatfix.metrics(out, k, ts, b, cfg, st)
        avoided = base["worker_hours_high_or_worse"] - m["worker_hours_high_or_worse"]
        rows.append({"id": o["id"], "label": o["label"], "capex_central": o["capex"]["central"], "capex_range": [o["capex"]["low"], o["capex"]["high"]],
                     "shift_mean_wbgt_after": m["shift_mean_wbgt"], "wbgt_drop": round(base["shift_mean_wbgt"] - m["shift_mean_wbgt"], 2),
                     "peak_t_in_after": m["peak_t_in"], "worker_hours_high_avoided_month": avoided,
                     "inr_per_worker_hour_avoided": round(o["capex"]["central"] / avoided) if avoided > 0 else None})
    rows.sort(key=lambda r: (-r["worker_hours_high_avoided_month"], -r["wbgt_drop"], r["capex_central"]))
    value = [r for r in rows if r["inr_per_worker_hour_avoided"]]
    best_value = min(value, key=lambda r: r["inr_per_worker_hour_avoided"]) if value else None
    data = {"building": bid, "baseline": {k: base[k] for k in ("shift_mean_wbgt", "peak_t_in", "shift_hours_high_or_worse", "worker_hours_high_or_worse")},
            "options": rows, "most_effective": rows[0]["id"], "best_value": best_value["id"] if best_value else None,
            "reference": "synthetic hot-season reference month; one measure at a time", "data_class": "SIMULATED ESTIMATE",
            "costs": "HeatShed planning estimates, not quotes"}
    return data, f"{bid}: most effective {rows[0]['label']}", f"/heatfix?building={bid}&m={rows[0]['id']}"


def generate_report(user, kind="estate", building_id=None):
    if kind == "building":
        bid = _bid(user, building_id)
        path, title = f"/reports/building/{bid}.pdf", f"Building report {bid} (PDF)"
    else:
        path, title = "/reports/estate.pdf", "Estate heat report (PDF)"
    return ({"download": path, "title": title, "note": "Generated on download with your permissions; the download is recorded in the activity log.",
             "contents": "Readings, alerts, plans and work orders with sources, units, model versions and the simulated-data disclaimer."},
            f"{title} ready", "/reports")


def propose_alert_acknowledgement(user, alert_id):
    try:
        aid = int(alert_id)
    except (TypeError, ValueError):
        raise ToolError("Give a numeric alert id")
    a = heatalert.get_alert(aid)
    if a is None:
        raise ToolError(f"Alert #{aid} does not exist")
    _bid(user, a["building_id"])
    if a["status"] != "open" or a["workflow"] == "resolved":
        raise ToolError(f"Alert #{aid} has no active heat condition, so it cannot be acknowledged")
    p = {"kind": "acknowledge_alert", "alert_id": aid, "building_id": a["building_id"], "severity": a.get("current_severity") or a["severity"],
         "workflow": a["workflow"], "title": f"Acknowledge alert #{aid} on {a['building_id']}"}
    return ({"proposal": p, "needs_confirmation": True, "note": "Not acknowledged yet. The user must press Confirm."},
            f"Acknowledgement of alert #{aid} prepared (awaiting your confirmation)", f"/heatalert?alert={aid}")


def heat_action_plan(user, budget_inr, top_n=3, peak_extra_c=4.0, objective="exposure"):
    """Connected workflow built only from the tools above: heatwave exposure ranking → diagnosis →
    measure comparison → budget optimiser → work-order PROPOSALS → report link."""
    steps = []

    def step(name, fn, *a, **k):
        data, summ, link = fn(user, *a, **k)
        steps.append({"name": name, "ok": True, "summary": summ, "link": link})
        return data

    top_n = max(1, min(int(top_n or 3), 5))
    ov = step("estate_overview", estate_overview)
    wave = step("simulate_heatwave", simulate_heatwave, None, peak_extra_c)
    top = [b["building_id"] for b in wave["buildings"][:top_n]]
    focus = []
    for bid in top:
        d = step("diagnose_building", diagnose_building, bid)
        try:
            c = step("compare_fixes", compare_fixes, bid)
        except ToolError as e:
            steps.append({"name": "compare_fixes", "ok": False, "summary": str(e), "link": None})
            c = None
        w = next(x for x in wave["buildings"] if x["building_id"] == bid)
        focus.append({"building": bid, "name": w["name"], "heatwave": w["heatwave"], "reference": w["reference"],
                      "likely_causes": [x["cause"] for x in d["causes"] if x["status"] == "likely"],
                      "missing_information": d["missing_information"][:2],
                      "best_measures": (c["options"][:3] if c else [])})
    plan = step("optimise_budget", optimise_budget, budget_inr, objective)
    proposals = []
    for p in plan["picks"][:5]:
        ids = p.get("measure_ids") or []
        if ids:
            data = step("propose_work_order", propose_work_order, p["building"], None, ids, "high" if p["building"] in top else "medium")
            proposals.append(data["proposal"])
    rep = step("generate_report", generate_report)
    data = {"budget": plan["budget"], "spent": plan["spent"], "remaining": plan["remaining"], "goal": plan["goal"],
            "heatwave_assumption": wave["assumption"], "priority_buildings": focus, "investment": plan,
            "proposals": proposals, "report": rep, "steps": steps,
            "alerts_now": ov["alerts"], "worker_protection": [
                "Until measures are installed: shift the heaviest work out of 12:00–16:00 in the priority sheds, add rest breaks in shade and "
                "drinking water at work points, and watch new or returning workers (acclimatisation). Final decisions rest with the site's safety staff."],
            "data_class": "SIMULATED ESTIMATES on a fictional estate; costs are planning estimates; nothing has been created or changed"}
    return data, f"Plan: {len(plan['picks'])} buildings funded for {inr(plan['spent'])} of {inr(plan['budget'])}; {len(proposals)} work orders proposed", "/budget"


B = {"type": "string", "description": "Building ID such as B-12"}
M = {"type": "array", "items": {"type": "string", "enum": MEASURE_IDS}, "description": "HeatFix measure IDs"}
TOOLS = {
    "estate_overview": (estate_overview, "Current state of the estate: plant clock, buildings by heat level, hottest buildings, alert and work-order counts.", {}),
    "list_alerts": (list_alerts, "List heat alerts (simulated events).", {"status": {"type": "string", "enum": ["open", "closed", "any"]},
                                                                          "severity": {"type": "string", "enum": ["medium", "high", "critical"]}, "building_id": B}),
    "building_status": (building_status, "Current readings and properties of one building.", {"building_id": B}),
    "diagnose_building": (diagnose_building, "Likely causes of heat in a building, with evidence.", {"building_id": B}),
    "fix_options": (fix_options, "Cooling measures that apply to a building, with cost ranges.", {"building_id": B}),
    "simulate_fix": (simulate_fix, "Simulate measures on a building with the thermal model: heat before vs after.", {"building_id": B, "measures": M}),
    "roi_estimate": (roi_estimate, "Costs, NPV range, payback and break-even for measures on a building.",
                     {"building_id": B, "measures": M, "value_per_worker_shift": {"type": "number", "description": "₹ per worker-shift, optional"}}),
    "optimise_budget": (optimise_budget, "Pick the best packages across buildings for a budget (OR-Tools).",
                        {"budget_inr": {"type": "number", "description": "Budget in rupees (₹20 lakh = 2000000)"},
                         "objective": {"type": "string", "enum": list(budget.OBJECTIVES)}, "max_measures": {"type": "integer", "minimum": 1, "maximum": 3},
                         "building_ids": {"type": "array", "items": B, "description": "Optional: only these buildings"}}),
    "list_work_orders": (list_work_orders, "List HeatAction work orders.", {"status": {"type": "string"}, "building_id": B, "overdue": {"type": "boolean"}}),
    "propose_work_order": (propose_work_order, "Prepare a work order for the user to confirm. Never creates it directly.",
                           {"building_id": B, "title": {"type": "string"}, "measures": M,
                            "priority": {"type": "string", "enum": list(actions.PRIORITIES)}, "due_date": {"type": "string", "description": "YYYY-MM-DD"}}),
    "temperature_history": (temperature_history, "Recent hourly indoor air, WBGT estimate and outdoor temperature for one building, up to the plant clock.",
                            {"building_id": B, "hours": {"type": "integer", "minimum": 6, "maximum": 240}}),
    "simulate_heatwave": (simulate_heatwave, "READ-ONLY what-if: how a heatwave (+°C at peak) would raise heat exposure in each building. Changes nothing.",
                          {"building_ids": {"type": "array", "items": B}, "peak_extra_c": {"type": "number", "minimum": 1, "maximum": 8}}),
    "compare_fixes": (compare_fixes, "Simulate every applicable cooling measure on its own for one building and rank them (effect, cost, ₹ per worker-hour avoided).",
                      {"building_id": B}),
    "generate_report": (generate_report, "Get a download link for the estate or a building PDF report.",
                        {"kind": {"type": "string", "enum": ["estate", "building"]}, "building_id": B}),
    "propose_alert_acknowledgement": (propose_alert_acknowledgement, "Prepare acknowledging a heat alert for the user to confirm. Never acknowledges directly. "
                                      "Only use when the user explicitly asks to acknowledge.", {"alert_id": {"type": "integer"}}),
    "heat_action_plan": (heat_action_plan, "Whole workflow in one call: heatwave exposure ranking, diagnosis and measure comparison for the top buildings, "
                         "budget optimisation, work-order proposals (unconfirmed) and a report link. Use for 'heatwave + budget + plan' requests.",
                         {"budget_inr": {"type": "number"}, "top_n": {"type": "integer", "minimum": 1, "maximum": 5},
                          "peak_extra_c": {"type": "number", "minimum": 1, "maximum": 8}, "objective": {"type": "string", "enum": list(budget.OBJECTIVES)}}),
    "weather_kinfra": (weather_kinfra, "Real outdoor weather for the KINFRA Thumba study area (Open-Meteo), with freshness.", {}),
    "satellite_summary": (satellite_summary, "Status of the Landsat surface-temperature layer for KINFRA.", {}),
}
REQUIRED = {"building_status": ["building_id"], "diagnose_building": ["building_id"], "fix_options": ["building_id"],
            "simulate_fix": ["building_id", "measures"], "roi_estimate": ["building_id", "measures"], "optimise_budget": ["budget_inr"],
            "propose_work_order": ["building_id"], "temperature_history": ["building_id"], "compare_fixes": ["building_id"],
            "propose_alert_acknowledgement": ["alert_id"], "heat_action_plan": ["budget_inr"]}


def schemas():
    return [{"name": n, "description": d, "input_schema": {"type": "object", "properties": p, "required": REQUIRED.get(n, [])}}
            for n, (_, d, p) in TOOLS.items()]


CARD_TYPES = {"estate_overview": "ranking", "building_status": "building", "diagnose_building": "diagnosis", "fix_options": "options",
              "compare_fixes": "fix_compare", "simulate_fix": "before_after", "roi_estimate": "roi", "optimise_budget": "budget",
              "list_alerts": "alerts", "list_work_orders": "work_orders", "propose_work_order": "proposal", "propose_alert_acknowledgement": "proposal",
              "generate_report": "report", "weather_kinfra": "weather", "satellite_summary": "satellite", "temperature_history": "history",
              "simulate_heatwave": "heatwave", "heat_action_plan": "plan"}


def card(name, data, summary, link):
    """Structured card for the UI. The payload is the tool's own backend result; no model-written numbers."""
    if name not in CARD_TYPES or data is None:
        return None
    return {"type": CARD_TYPES[name], "tool": name, "title": summary, "link": link, "data": data}


def run(user, name, args):
    """Run a tool. Returns a trace entry; never raises for user-facing errors."""
    if name not in TOOLS:
        return {"name": name, "input": args, "ok": False, "error": "Unknown tool", "summary": "Unknown tool", "link": None, "result": None}
    fn = TOOLS[name][0]
    try:
        data, summ, link = fn(user, **{k: v for k, v in (args or {}).items() if v is not None})
        return {"name": name, "input": args, "ok": True, "summary": summ, "link": link, "result": data, "card": card(name, data, summ, link)}
    except ToolError as e:
        return {"name": name, "input": args, "ok": False, "error": str(e), "summary": str(e), "link": None, "result": None}
    except TypeError as e:
        return {"name": name, "input": args, "ok": False, "error": f"Bad arguments: {e}", "summary": "Bad arguments", "link": None, "result": None}
    except (ValueError, LookupError) as e:          # invalid numbers etc. from the services: report, never crash the chat
        return {"name": name, "input": args, "ok": False, "error": str(e)[:300], "summary": str(e)[:120], "link": None, "result": None}
