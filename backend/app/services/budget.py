"""Budget Optimiser: choose at most one HeatFix package per building to get the most value from a
fixed budget, solved exactly with OR-Tools CP-SAT (not a sorted list).

Candidates: every applicable, modelled, non-conflicting package of up to `max_measures` measures for
each building in scope, all simulated together with the thermal model on the reference month.

Objectives
  exposure        maximise worker-hours per year moved out of High-or-worse heat
  npv             maximise total NPV (central productivity case)
  high_risk_first exposure reduction weighted by how bad the building is today
                  (×5 if it has Critical shift hours, ×2 if High, ×1 otherwise)
"""
import json
import time

from ortools.sat.python import cp_model

from app.db import connect
from app.services import heatalert, heatfix, roi

OBJECTIVES = {
    "exposure": "Most worker-hours taken out of High-or-worse heat",
    "npv": "Highest total net present value (central case)",
    "high_risk_first": "Worst buildings first (exposure weighted by today's risk)",
}
FRONTIER = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0)


def candidates(con, building_ids, max_measures, assumptions):
    bs = [heatfix.get_building(con, bid) for bid in building_ids]
    variants, index = [], []
    for b in bs:
        variants.append((b, []))
        index.append((b["id"], None))
        for c in heatfix.combos(b, max_measures):
            variants.append((b, c))
            index.append((b["id"], c))
    out, ts = heatfix.run_variants(con, variants)
    cfg_all, s = heatalert.get_config(con), heatalert.get_settings(con)
    ov = heatfix.cost_overrides(con)
    costs = {m: heatfix.unit_cost(con, m, ov)[:3] for m in heatfix.BY_ID}
    by_b = {b["id"]: b for b in bs}
    base_m, cands = {}, []
    for j, (bid, c) in enumerate(index):
        b = by_b[bid]
        m = heatfix.metrics(out, j, ts, b, cfg_all[b["workload_class"]], s, assumptions["t_ref_c"])
        if c is None:
            base_m[bid] = m
            continue
        fin = roi.evaluate(b, c, base_m[bid], m, assumptions, costs)
        wh = int(round((base_m[bid]["worker_hours_high_or_worse"] - m["worker_hours_high_or_worse"]) * assumptions["hot_months"]))
        cands.append({"building_id": bid, "measures": c, "labels": [heatfix.BY_ID[x]["label"] for x in c],
                      "capex": fin["capex"], "npv": fin["cases"]["central"]["npv"], "npv_low": fin["cases"]["low"]["npv"],
                      "npv_high": fin["cases"]["high"]["npv"], "payback_years": fin["cases"]["central"]["payback_years"],
                      "worker_hours_avoided": wh,
                      "shift_mean_wbgt_drop": round(base_m[bid]["shift_mean_wbgt"] - m["shift_mean_wbgt"], 2),
                      "critical_hours_avoided": base_m[bid]["shift_hours_critical"] - m["shift_hours_critical"]})
    weights = {bid: 5 if bm["shift_hours_critical"] > 0 else 2 if bm["shift_hours_high_or_worse"] > 0 else 1 for bid, bm in base_m.items()}
    return cands, base_m, weights


def _value(c, objective, weights):
    if objective == "npv":
        return c["npv"]
    if objective == "high_risk_first":
        return c["worker_hours_avoided"] * weights[c["building_id"]]
    return c["worker_hours_avoided"]


def solve(cands, budget, objective, weights, time_limit=10.0):
    useful = [c for c in cands if _value(c, objective, weights) > 0 and c["capex"] <= budget]
    if not useful:
        return [], "OPTIMAL"
    mdl = cp_model.CpModel()
    x = [mdl.NewBoolVar(f"x{i}") for i in range(len(useful))]
    by_b = {}
    for i, c in enumerate(useful):
        by_b.setdefault(c["building_id"], []).append(x[i])
    for v in by_b.values():
        mdl.AddAtMostOne(v)
    mdl.Add(sum(int(round(c["capex"] / 100)) * x[i] for i, c in enumerate(useful)) <= int(budget // 100))
    mdl.Maximize(sum(int(round(_value(c, objective, weights))) * x[i] for i, c in enumerate(useful)))
    sv = cp_model.CpSolver()
    sv.parameters.max_time_in_seconds = time_limit
    sv.parameters.num_workers = 4
    st = sv.Solve(mdl)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return [], sv.StatusName(st)
    return [c for i, c in enumerate(useful) if sv.Value(x[i])], sv.StatusName(st)


def greedy(cands, budget, objective, weights):
    """The 'sorted list' approach for comparison: best value per rupee first, one package per building."""
    pool = sorted((c for c in cands if _value(c, objective, weights) > 0 and c["capex"] > 0),
                  key=lambda c: _value(c, objective, weights) / c["capex"], reverse=True)
    left, used, pick = budget, set(), []
    for c in pool:
        if c["building_id"] not in used and c["capex"] <= left:
            pick.append(c)
            used.add(c["building_id"])
            left -= c["capex"]
    return pick


def _totals(sel, objective, weights):
    return {"capex": sum(c["capex"] for c in sel), "npv": sum(c["npv"] for c in sel),
            "worker_hours_avoided": sum(c["worker_hours_avoided"] for c in sel),
            "objective_value": sum(_value(c, objective, weights) for c in sel), "buildings": len(sel)}


def optimise(building_ids, budget, objective, max_measures, overrides, user):
    from app.services.auth import iso, now_utc
    t0 = time.time()
    with connect() as con:
        a = roi.merge(con, overrides)
        cands, base_m, weights = candidates(con, building_ids, max_measures, a)
    sel, status = solve(cands, budget, objective, weights)
    gr = greedy(cands, budget, objective, weights)
    frontier = []
    for f in FRONTIER:
        s2, _ = solve(cands, budget * f, objective, weights, time_limit=4.0)
        frontier.append({"budget": round(budget * f), **_totals(s2, objective, weights)})
    by_b = {}
    for c in cands:
        by_b.setdefault(c["building_id"], []).append(c)
    picks = []
    tot_wh = sum(c["worker_hours_avoided"] for c in sel) or 1
    for c in sorted(sel, key=lambda c: -_value(c, objective, weights)):
        alts = sorted((o for o in by_b[c["building_id"]] if o is not c and _value(o, objective, weights) > 0),
                      key=lambda o: -_value(o, objective, weights))
        bm = base_m[c["building_id"]]
        why = [f"Moves {c['worker_hours_avoided']:,} worker-hours a year out of High-or-worse heat "
               f"({100 * c['worker_hours_avoided'] / tot_wh:.0f}% of this plan's total)."]
        if c["worker_hours_avoided"]:
            why.append(f"Costs about ₹{c['capex'] / c['worker_hours_avoided']:,.0f} per worker-hour avoided in the first year.")
        if objective == "high_risk_first":
            why.append(f"Weighted ×{weights[c['building_id']]} because the building has "
                       f"{bm['shift_hours_critical']} Critical and {bm['shift_hours_high_or_worse']} High-or-worse shift hours in the reference month.")
        if alts:
            best = alts[0]
            if _value(best, objective, weights) > _value(c, objective, weights):
                why.append(f"A stronger option exists here ({' + '.join(best['labels'])}, ₹{best['capex']:,}) but the budget is better spent elsewhere.")
            else:
                why.append(f"Best of {len(by_b[c['building_id']])} packages tested for this building within the budget.")
        picks.append({**c, "why": why, "baseline": {k: bm[k] for k in ("shift_hours_high_or_worse", "shift_hours_critical", "worker_hours_high_or_worse", "shift_mean_wbgt")}})
    skipped = [{"building_id": bid, "reason": "No package reduces heat exposure here" if not any(_value(c, objective, weights) > 0 for c in by_b.get(bid, []))
                else "Other buildings gave more value for the money"}
               for bid in building_ids if bid not in {p["building_id"] for p in picks}]
    result = {
        "budget": budget, "objective": objective, "objective_label": OBJECTIVES[objective], "max_measures": max_measures,
        "status": status, "solver": "OR-Tools CP-SAT", "candidates_tested": len(cands), "buildings_in_scope": len(building_ids),
        "selected": picks, "skipped": skipped, "totals": _totals(sel, objective, weights),
        "greedy": {"totals": _totals(gr, objective, weights), "selected": [{"building_id": c["building_id"], "labels": c["labels"], "capex": c["capex"]} for c in gr]},
        "frontier": frontier, "assumptions": a, "weights": weights if objective == "high_risk_first" else None,
        "seconds": round(time.time() - t0, 1),
        "notes": ["Each building gets at most one package; costs use central unit costs.",
                  "Worker-hours are simulated shift hours at High or worse × workers × hot months per year.",
                  "All values are SIMULATED ESTIMATES for the fictional estate."],
    }
    with connect() as con:
        rid = con.execute("INSERT INTO budget_runs (created_at, created_by, params, result) VALUES (?,?,?,?)",
                          (iso(now_utc()), user["email"], json.dumps({"budget": budget, "objective": objective, "max_measures": max_measures,
                                                                       "building_ids": building_ids}), json.dumps(result))).lastrowid
    result["run_id"] = rid
    return result
