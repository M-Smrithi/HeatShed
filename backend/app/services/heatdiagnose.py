"""HeatDiagnose: explainable, rule-based "why is this building hot?".

Each possible cause gets points from evidence checks. Every check records the value it
looked at and the rule it used, so the result can be explained line by line. The output is
a ranked list of LIKELY causes, not confirmed findings. The AI Copilot may put this into
words but never invents a diagnosis.
"""
from statistics import mean, median

from app.db import connect, parse_ts, row_to_building
from app.data.demo_estate import SHIFT

ABSORBING_UNINSULATED = {"metal_bare", "metal_painted_dark", "asbestos_cement"}


def _check(label, value, unit, rule, passed, weight):
    return {"check": label, "value": None if value is None else round(value, 2), "unit": unit,
            "rule": rule, "passed": bool(passed), "weight": weight, "source": "reading" if unit != "attribute" else "building record"}


def _work_vs_off(rows):
    """Compare working days with days off over the last week (same hours, same building)."""
    by_day = {}
    for r in rows:
        by_day.setdefault(r["ts"][:10], []).append(r)
    days = [d for d in by_day.values() if len(d) == 24]
    work = [d for d in days if parse_ts(d[0]["ts"]).weekday() in SHIFT["workdays"]]
    off = [d for d in days if parse_ts(d[0]["ts"]).weekday() not in SHIFT["workdays"]]
    if not work or not off:
        return None, None

    def shift_hours(d):
        return mean(r["t_in"] - r["t_out"] for r in d if 9 <= parse_ts(r["ts"]).hour <= 11)

    def peak(d):
        return max(r["t_in"] - r["t_out"] for r in d)
    return (mean(shift_hours(d) for d in work) - mean(shift_hours(d) for d in off),
            mean(peak(d) for d in work) - mean(peak(d) for d in off))


def _features(rows, building, week_rows):
    by_day = {}
    for r in rows:
        by_day.setdefault(r["ts"][:10], []).append(r)
    days = [d for d in by_day.values() if len(d) == 24]
    f = {"full_days": len(days)}
    if not days:
        return f
    f["peak_excess"] = mean(max(r["t_in"] - r["t_out"] for r in d) for d in days)
    f["peak_hour"] = mean(parse_ts(max(d, key=lambda r: r["t_in"])["ts"]).hour for d in days)
    f["roof_minus_indoor"] = mean(max(r["t_roof"] - r["t_in"] for r in d if 10 <= parse_ts(r["ts"]).hour <= 16) for d in days)
    f["night_excess"] = mean(r["t_in"] - r["t_out"] for d in days for r in d if parse_ts(r["ts"]).hour <= 5)
    f["shift_effect"], f["workday_minus_offday_peak"] = _work_vs_off(week_rows)
    hot = max(rows, key=lambda r: r["wbgt_est"])
    f["rh_at_wbgt_peak"] = hot["rh_in"]
    f["wetbulb_depression_at_peak"] = hot["t_in"] - hot["t_nwb_est"]
    f["max_t_out"] = max(r["t_out"] for r in rows)
    return f


def diagnose(building_id: str, window_hours: int = 72):
    with connect() as con:
        r = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if r is None:
            return None
        b = row_to_building(r)
        cursor = con.execute("SELECT cursor_ts FROM sim_state WHERE id=1").fetchone()[0]
        rows = [dict(x) for x in con.execute(
            "SELECT * FROM (SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT ?) ORDER BY ts",
            (building_id, cursor, window_hours))]
        week_rows = [dict(x) for x in con.execute(
            "SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT 168", (building_id, cursor))]
        week_rows.reverse()
        daily_max = [x[0] for x in con.execute(
            "SELECT MAX(t_out) FROM weather WHERE estate_id=? GROUP BY substr(ts,1,10)", (b["estate_id"],))]
    f = _features(rows, b, week_rows)
    result = {"building_id": building_id, "cursor_ts": cursor, "window_hours": window_hours,
              "data_status": "simulated", "features": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in f.items()}}
    if f["full_days"] == 0:
        result.update({"causes": [], "summary": "Not enough data yet: at least one full day of readings is needed.",
                       "missing_information": ["At least 24 hourly readings ending at midnight"]})
        return result

    roof_abs = b["roof_type"] in ABSORBING_UNINSULATED
    usual_hot_day = sorted(daily_max)[int(0.75 * (len(daily_max) - 1))]
    causes = [
        ("roof_solar_gain", "Sun heating the roof", [
            _check("Roof hotter than indoor air at midday", f["roof_minus_indoor"], "C", "> 20 C", f["roof_minus_indoor"] > 20, 0.35),
            _check("Indoor peak in the afternoon", f["peak_hour"], "hour", "between 12:00 and 16:00", 12 <= f["peak_hour"] <= 16, 0.15),
            _check("Roof absorbs sun and has no insulation", None, "attribute", f"roof = {b['roof_label']}", roof_abs, 0.30),
            _check("Indoor peak well above outdoor", f["peak_excess"], "C", "> 4 C", f["peak_excess"] > 4, 0.20),
        ], "Inspect roof colour, condition and insulation; check whether a reflective coating or insulation is feasible."),
        ("poor_ventilation", "Not enough air flow", [
            _check("Still warmer than outside at night", f["night_excess"], "C", "> 1.5 C (00:00-05:00)", f["night_excess"] > 1.5, 0.35),
            _check("Low ventilation rate", b["ach"], "attribute", "< 5 air changes per hour", b["ach"] < 5, 0.35),
            _check("Indoor peak far above outdoor", f["peak_excess"], "C", "> 5 C", f["peak_excess"] > 5, 0.30),
        ], "Check ridge vents, wall openings and exhaust fans; measure air speed at work stations."),
        ("machinery_heat", "Heat from machines and processes", [
            _check("Warmer in shift hours on working days than on days off", f["shift_effect"], "C", "> 1.0 C (09:00-11:00, last 7 days)", f["shift_effect"] is not None and f["shift_effect"] > 1.0, 0.50),
            _check("High machine heat for this use", b["machine_w_m2"], "attribute", ">= 20 W/m2", b["machine_w_m2"] >= 20, 0.30),
            _check("Hotter on working days than off days", f["workday_minus_offday_peak"], "C", "> 1.0 C", f["workday_minus_offday_peak"] is not None and f["workday_minus_offday_peak"] > 1.0, 0.20),
        ], "List heat-producing equipment and check whether hot exhaust is vented outside or shielded."),
        ("high_humidity", "Humid air limits sweat cooling", [
            _check("Humidity at the hottest hour", f["rh_at_wbgt_peak"], "%", "> 60 %", f["rh_at_wbgt_peak"] > 60, 0.50),
            _check("Air temperature close to wet-bulb", f["wetbulb_depression_at_peak"], "C", "< 7 C", f["wetbulb_depression_at_peak"] < 7, 0.50),
        ], "Avoid evaporative (water) coolers here; prefer air movement and reducing heat gain."),
        ("hot_weather", "Unusually hot weather outside", [
            _check("Hot days compared with the month", f["max_t_out"], "C", f">= {usual_hot_day:.1f} C (top quarter of days)", f["max_t_out"] >= usual_hot_day, 0.60),
            _check("Building adds little heat of its own", f["peak_excess"], "C", "< 3 C above outdoor", f["peak_excess"] < 3, 0.40),
        ], "Plan work-rest schedules and hydration for hot days; check the weather forecast daily."),
    ]
    out = []
    for key, label, checks, inspect in causes:
        score = round(sum(c["weight"] for c in checks if c["passed"]), 2)
        conf = "high" if score >= 0.65 else "medium" if score >= 0.4 else "low"
        out.append({"cause": key, "label": label, "score": score, "confidence": conf,
                    "status": "likely" if conf == "high" else "possible" if conf == "medium" else "unlikely",
                    "evidence": checks, "recommended_inspection": inspect})
    out.sort(key=lambda c: -c["score"])
    top = [c for c in out if c["status"] == "likely"] or [c for c in out if c["status"] == "possible"][:1]
    names = " and ".join(c["label"].lower() for c in top) if top else "no single dominant cause"
    result["causes"] = out
    result["summary"] = (f"{b['name']}: most likely contributing factors are {names}. "
                         f"These are likely causes from simulated data, not confirmed site findings.")
    result["missing_information"] = [
        "All readings are simulated; no on-site measurements yet",
        "Air speed at work stations was not measured",
        "Roof condition, colour and insulation have not been inspected",
        "Machine heat output is estimated from the building's use type",
    ]
    return result
