"""HeatFix: test cooling measures on a building with the same thermal model as the baseline.

Reference period: the no-scenario synthetic hot-season month (weather_baseline), so results
never depend on a demo scenario that happens to be running. Every number is a SIMULATED
ESTIMATE for a fictional building.
"""
import itertools
import json

import numpy as np

from app.data.demo_estate import SHIFT
from app.data.interventions import BY_ID, CATALOGUE, SOURCE_NOTE
from app.db import row_to_building, ts_str
from app.services import heatalert, simrun
from app.thermal import model, weather as wgen

DISPLAY_FROM, DISPLAY_TO = "2026-03-16T00:00", "2026-03-21T23:00"   # covers the synthetic heatwave
T_REF_DEFAULT = 27.0


class FixError(ValueError):
    pass


# ---------------------------------------------------------------- catalogue
def cost_overrides(con) -> dict:
    r = con.execute("SELECT value FROM app_settings WHERE key='catalogue_costs'").fetchone()
    return json.loads(r["value"]) if r else {}


def unit_cost(con, mid, overrides=None):
    lo, mid_c, hi = BY_ID[mid]["unit_cost"]
    ov = (overrides if overrides is not None else cost_overrides(con)).get(mid)
    if ov is not None:
        scale = ov / mid_c
        return round(lo * scale), round(ov), round(hi * scale), True
    return lo, mid_c, hi, False


def catalogue(con):
    ov = cost_overrides(con)
    out = []
    for m in CATALOGUE:
        lo, c, hi, edited = unit_cost(con, m["id"], ov)
        out.append({k: m[k] for k in ("id", "label", "group", "modelled", "what", "changes", "om_pct", "life_yr", "caveat")}
                   | {"unit_cost": {"low": lo, "central": c, "high": hi, "edited": edited},
                      "electricity_kw_per_unit": m["kw_per_unit"], "runs": m["runs"], "generates_power": bool(m.get("pv"))})
    return {"measures": out, "source_note": SOURCE_NOTE}


def get_building(con, bid):
    r = con.execute("SELECT * FROM buildings WHERE id=?", (bid,)).fetchone()
    if r is None:
        return None
    return row_to_building(r)


def options(con, b):
    """Catalogue entries with applicability, quantity and cost for one building."""
    ov = cost_overrides(con)
    out = []
    for m in CATALOGUE:
        ok, why = applies(b, m)
        qty, unit = m["qty"](b)
        lo, c, hi, edited = unit_cost(con, m["id"], ov)
        out.append({"id": m["id"], "label": m["label"], "group": m["group"], "modelled": m["modelled"], "applicable": bool(ok),
                    "reason": None if ok else why, "what": m["what"], "changes": m["changes"], "caveat": m["caveat"],
                    "quantity": qty, "unit": unit,
                    "capex": {"low": round(qty * lo), "central": round(qty * c), "high": round(qty * hi), "edited": edited},
                    "life_yr": m["life_yr"], "om_pct": m["om_pct"]})
    return out


def applies(b, m):
    """Catalogue rule plus what is already installed on the building (HeatAction)."""
    installed = b.get("retrofits") or []
    if m["id"] in installed:
        return False, "Already installed"
    same = [BY_ID[x]["label"] for x in installed if BY_ID[x]["group"] == m["group"]]
    if same:
        return False, f"Alternative already installed: {same[0]}"
    return m["applies"](b)


def validate(b, measures):
    seen = {}
    for mid in measures:
        m = BY_ID.get(mid)
        if m is None:
            raise FixError(f"Unknown measure '{mid}'")
        if not m["modelled"]:
            raise FixError(f"{m['label']} is not modelled, so its effect cannot be simulated.")
        ok, why = applies(b, m)
        if not ok:
            raise FixError(f"{m['label']} does not apply to {b['id']}: {why}")
        if m["group"] in seen:
            raise FixError(f"{m['label']} and {BY_ID[seen[m['group']]]['label']} are alternatives; pick one.")
        seen[m["group"]] = mid
    if len(set(measures)) != len(measures):
        raise FixError("A measure is listed twice")


def overrides_for(b, measures):
    base = {k: float(v[0]) for k, v in model.building_params([b]).items()}
    p = dict(base)
    for mid in measures:
        p.update(BY_ID[mid]["effect"](b, p))
    return {k: v for k, v in p.items() if v != base[k]}


# ---------------------------------------------------------------- simulation & metrics
def reference_weather(con):
    w = simrun.weather_series(con, "weather_baseline")
    return w


def _shift_mask(ts):
    return np.array([t.weekday() in SHIFT["workdays"] and SHIFT["start_hour"] <= t.hour < SHIFT["end_hour"] for t in ts])


def run_variants(con, variants):
    """variants: list of (building_dict, measures). Returns (outputs, timestamps) without spin-up."""
    w = reference_weather(con)
    bs = [v[0] for v in variants]
    ov = [overrides_for(b, ms) if ms else None for b, ms in variants]
    out = model.simulate(bs, w, ov)
    skip = wgen.SPINUP_DAYS * 24
    return {k: v[skip:] for k, v in out.items()}, w["ts"][skip:]


def levels(wb, t_in, th, s):
    """Vectorised version of the HeatAlert level rule (max of WBGT rule and indoor-temperature rule)."""
    lw = np.select([wb >= th["red"], wb >= th["orange"], wb >= th["yellow"]], [3, 2, 1], 0)
    li = np.select([t_in >= s["indoor_temp_critical"], t_in >= s["indoor_temp_high"], t_in >= s["indoor_temp_medium"]], [3, 2, 1], 0)
    return np.maximum(lw, li)


def metrics(out, j, ts, b, cfg, settings, t_ref=T_REF_DEFAULT):
    """Metrics for column j of a simulation output, for building b."""
    shift = _shift_mask(ts)
    th = heatalert.thresholds(cfg)
    t_in, wb = out["t_in"][:, j], out["wbgt_est"][:, j]
    lv = levels(wb, t_in, th, settings)
    s_t, s_w, s_l = t_in[shift], wb[shift], lv[shift]
    hours_high = int((s_l >= 2).sum())
    hours_crit = int((s_l == 3).sum())
    return {
        "peak_t_in": round(float(t_in.max()), 2), "peak_wbgt": round(float(wb.max()), 2),
        "shift_mean_t_in": round(float(s_t.mean()), 2), "shift_mean_wbgt": round(float(s_w.mean()), 2),
        "shift_peak_wbgt": round(float(s_w.max()), 2),
        "shift_hours": int(shift.sum()), "shift_hours_high_or_worse": hours_high, "shift_hours_critical": hours_crit,
        "worker_hours_high_or_worse": hours_high * int(b["workers"]),
        "worker_hours_critical": hours_crit * int(b["workers"]),
        "excess_degC_above_ref": round(float(np.maximum(0, s_t - t_ref).mean()), 3),
        "thresholds": th,
    }


def simulate(con, bid, measures, t_ref=T_REF_DEFAULT):
    b = get_building(con, bid)
    if b is None:
        raise FixError(f"Building {bid} not found", )
    validate(b, measures)
    if not measures:
        raise FixError("Choose at least one measure.")
    variants = [(b, []), (b, list(measures))] + ([(b, [m]) for m in measures] if len(measures) > 1 else [])
    out, ts = run_variants(con, variants)
    cfg = heatalert.get_config(con)[b["workload_class"]]
    s = heatalert.get_settings(con)
    base = metrics(out, 0, ts, b, cfg, s, t_ref)
    pkg = metrics(out, 1, ts, b, cfg, s, t_ref)
    singles = []
    if len(measures) > 1:
        for k, mid in enumerate(measures):
            m = metrics(out, 2 + k, ts, b, cfg, s, t_ref)
            singles.append({"id": mid, "label": BY_ID[mid]["label"], "shift_mean_wbgt_drop": round(base["shift_mean_wbgt"] - m["shift_mean_wbgt"], 2),
                            "worker_hours_high_avoided": base["worker_hours_high_or_worse"] - m["worker_hours_high_or_worse"]})
    sum_single = round(sum(x["shift_mean_wbgt_drop"] for x in singles), 2) if singles else None
    combined = round(base["shift_mean_wbgt"] - pkg["shift_mean_wbgt"], 2)
    keys = [ts_str(t) for t in ts]
    i0, i1 = keys.index(DISPLAY_FROM), keys.index(DISPLAY_TO) + 1
    series = [{"ts": keys[i], "t_out": round(float(out["t_out"][i, 0]), 2),
               "base_t_in": round(float(out["t_in"][i, 0]), 2), "fix_t_in": round(float(out["t_in"][i, 1]), 2),
               "base_wbgt": round(float(out["wbgt_est"][i, 0]), 2), "fix_wbgt": round(float(out["wbgt_est"][i, 1]), 2),
               "base_roof": round(float(out["t_roof"][i, 0]), 2), "fix_roof": round(float(out["t_roof"][i, 1]), 2)}
              for i in range(i0, i1)]
    notes = []
    if sum_single is not None:
        notes.append(f"Simulated together, the measures lower the shift-average WBGT estimate by {combined:.2f} °C; "
                     f"one at a time they add up to {sum_single:.2f} °C. Effects overlap, so a package is not the sum of its parts.")
    if "evaporative" in measures:
        notes.append("Evaporative coolers lower air temperature more than WBGT, because they also add humidity; "
                     "in humid coastal air the heat-stress gain is smaller than the temperature drop suggests.")
    if base["worker_hours_high_or_worse"] == 0:
        notes.append("This building has no shift hours at High or worse in the reference month, so exposure cannot fall further.")
    return {
        "building_id": bid, "building_name": b["name"], "measures": list(measures),
        "measure_labels": [BY_ID[m]["label"] for m in measures], "overrides": overrides_for(b, measures),
        "reference_period": f"{keys[0]} to {keys[-1]} (synthetic hot-season month with a 5-day heatwave; no demo scenario)",
        "baseline": base, "with_fix": pkg, "singles": singles,
        "change": {k: round(pkg[k] - base[k], 2) for k in ("peak_t_in", "peak_wbgt", "shift_mean_t_in", "shift_mean_wbgt",
                                                        "shift_hours_high_or_worse", "shift_hours_critical", "worker_hours_high_or_worse")},
        "series": series, "notes": notes,
        "data_class": "SIMULATED ESTIMATE",
        "caveat": "Model estimates for a fictional building on synthetic weather. Use them to compare options, not as a guarantee of site results.",
    }


def combos(b, max_size=3):
    """All applicable, modelled, non-conflicting packages of 1..max_size measures."""
    ids = [m["id"] for m in CATALOGUE if m["modelled"] and applies(b, m)[0]]
    out = []
    for k in range(1, max_size + 1):
        for c in itertools.combinations(ids, k):
            groups = [BY_ID[x]["group"] for x in c]
            if len(set(groups)) == len(groups):
                out.append(list(c))
    return out

