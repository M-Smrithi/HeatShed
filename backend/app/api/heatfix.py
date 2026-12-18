"""HeatFix, HeatROI, Budget Optimiser and saved plans.

Facility Managers can test fixes, see the money side and optimise across THEIR buildings, and save
plans for them. Changing catalogue costs or default financial assumptions is Admin only.
"""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.data.interventions import BY_ID
from app.db import connect
from app.services import budget, heatfix, roi
from app.services.auth import audit, check_building, get_current_user, iso, now_utc, require_admin

router = APIRouter(tags=["HeatFix, HeatROI, Budget"])


class FixBody(BaseModel):
    building_id: str = Field(..., max_length=12)
    measures: list[str] = Field(..., min_length=1, max_length=6)


class RoiBody(FixBody):
    assumptions: dict[str, float] = {}


class BudgetBody(BaseModel):
    budget_inr: float = Field(..., ge=10000, le=100_000_000)
    objective: Literal["exposure", "npv", "high_risk_first"] = "exposure"
    building_ids: list[str] | None = None
    max_measures: int = Field(2, ge=1, le=3)
    assumptions: dict[str, float] = {}


class PlanBody(BaseModel):
    name: str = Field(..., min_length=3, max_length=100)
    building_id: str = Field(..., max_length=12)
    measures: list[str] = Field(..., min_length=1, max_length=6)
    source: Literal["heatfix", "heatroi", "budget"] = "heatfix"
    budget_run_id: int | None = None
    notes: str | None = Field(None, max_length=1000)


class CostBody(BaseModel):
    central_unit_cost: float | None = Field(None, gt=0, le=10_000_000, description="null resets to the HeatShed default")


def _building(con, user, bid):
    b = heatfix.get_building(con, bid)
    if b is None:
        raise HTTPException(404, f"Building {bid} not found")
    check_building(user, bid)
    if not b["is_active"]:
        raise HTTPException(409, f"{bid} is archived")
    return b


# ---------------------------------------------------------------- catalogue
@router.get("/fix/catalogue")
def get_catalogue(user: dict = Depends(get_current_user)):
    with connect() as con:
        return heatfix.catalogue(con)


@router.put("/fix/catalogue/{measure_id}")
def set_cost(measure_id: str, body: CostBody, user: dict = Depends(require_admin)):
    if measure_id not in BY_ID:
        raise HTTPException(404, "Unknown measure")
    with connect() as con:
        ov = heatfix.cost_overrides(con)
        if body.central_unit_cost is None:
            ov.pop(measure_id, None)
        else:
            ov[measure_id] = body.central_unit_cost
        con.execute("INSERT INTO app_settings (key, value, note) VALUES ('catalogue_costs', ?, 'Admin edits to central unit costs') "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(ov),))
        audit(con, user, "catalogue_cost_update", "measure", measure_id, {"central_unit_cost": body.central_unit_cost})
        return heatfix.catalogue(con)


@router.get("/fix/options/{building_id}")
def get_options(building_id: str, user: dict = Depends(get_current_user)):
    with connect() as con:
        b = _building(con, user, building_id)
        return {"building_id": building_id, "options": heatfix.options(con, b)}


# ---------------------------------------------------------------- HeatFix & HeatROI
@router.post("/fix/simulate")
def simulate(body: FixBody, user: dict = Depends(get_current_user)):
    with connect() as con:
        _building(con, user, body.building_id)
        a = roi.get_assumptions(con)
        try:
            return heatfix.simulate(con, body.building_id, body.measures, a["t_ref_c"])
        except heatfix.FixError as e:
            raise HTTPException(422, str(e))


@router.post("/roi/evaluate")
def evaluate(body: RoiBody, user: dict = Depends(get_current_user)):
    with connect() as con:
        b = _building(con, user, body.building_id)
        try:
            a = roi.merge(con, body.assumptions)
            sim = heatfix.simulate(con, body.building_id, body.measures, a["t_ref_c"])
        except (heatfix.FixError, ValueError) as e:
            raise HTTPException(422, str(e))
        ov = heatfix.cost_overrides(con)
        costs = {m: heatfix.unit_cost(con, m, ov)[:3] for m in body.measures}
    fin = roi.evaluate(b, body.measures, sim["baseline"], sim["with_fix"], a, costs)
    return {"building_id": body.building_id, "building_name": b["name"], "measures": body.measures,
            "measure_labels": sim["measure_labels"], "heat": {"baseline": sim["baseline"], "with_fix": sim["with_fix"], "change": sim["change"]},
            "finance": fin, "data_class": "SIMULATED ESTIMATE",
            "caveat": "Planning estimate for a fictional building. Costs are HeatShed assumptions, not quotes; productivity is a literature-based range."}


@router.get("/roi/assumptions")
def get_assumptions(user: dict = Depends(get_current_user)):
    with connect() as con:
        return {"values": roi.get_assumptions(con), "notes": {k: n for k, (_, n) in roi.DEFAULTS.items()},
                "defaults": {k: v for k, (v, _) in roi.DEFAULTS.items()}, "limits": roi.LIMITS, "source": roi.SOURCE}


@router.put("/roi/assumptions")
def put_assumptions(values: dict[str, float], user: dict = Depends(require_admin)):
    with connect() as con:
        try:
            a = roi.merge(con, values)
        except ValueError as e:
            raise HTTPException(422, str(e))
        for k in values:
            con.execute("INSERT INTO app_settings (key, value, note) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (f"roi.{k}", str(a[k]), roi.DEFAULTS[k][1]))
        audit(con, user, "roi_assumptions_update", "app_settings", None, values)
        return {"values": roi.get_assumptions(con)}


# ---------------------------------------------------------------- Budget optimiser
@router.post("/budget/optimise")
def optimise(body: BudgetBody, user: dict = Depends(get_current_user)):
    with connect() as con:
        active = [r[0] for r in con.execute("SELECT id FROM buildings WHERE is_active=1 AND estate_id='demo' ORDER BY id")]
    allowed = active if user["role"] == "admin" else [b for b in active if b in user["building_ids"]]
    ids = allowed if body.building_ids is None else body.building_ids
    bad = [b for b in ids if b not in allowed]
    if bad:
        raise HTTPException(403 if user["role"] != "admin" else 422, f"Not available to optimise: {', '.join(bad)}")
    if not ids:
        raise HTTPException(422, "No buildings to optimise")
    try:
        r = budget.optimise(ids, body.budget_inr, body.objective, body.max_measures, body.assumptions, user)
    except ValueError as e:
        raise HTTPException(422, str(e))
    with connect() as con:
        audit(con, user, "budget_optimise", "budget_run", r["run_id"], {"budget": body.budget_inr, "objective": body.objective,
                                                                         "buildings": len(ids), "selected": len(r["selected"])})
    return r


@router.get("/budget/runs")
def runs(user: dict = Depends(get_current_user)):
    with connect() as con:
        rows = con.execute("SELECT id, created_at, created_by, params FROM budget_runs ORDER BY id DESC LIMIT 30").fetchall()
    out = []
    for r in rows:
        p = json.loads(r["params"])
        if user["role"] != "admin" and not set(p["building_ids"]) <= set(user["building_ids"]):
            continue
        out.append({"id": r["id"], "created_at": r["created_at"], "created_by": r["created_by"], **p})
    return out


@router.get("/budget/runs/{run_id}")
def run(run_id: int, user: dict = Depends(get_current_user)):
    with connect() as con:
        r = con.execute("SELECT * FROM budget_runs WHERE id=?", (run_id,)).fetchone()
    if r is None:
        raise HTTPException(404, "Run not found")
    p = json.loads(r["params"])
    if user["role"] != "admin" and not set(p["building_ids"]) <= set(user["building_ids"]):
        raise HTTPException(403, "This run includes buildings not assigned to you.")
    return {**json.loads(r["result"]), "run_id": run_id, "created_at": r["created_at"], "created_by": r["created_by"]}


# ---------------------------------------------------------------- saved plans (used by HeatAction)
def _plan(r):
    d = dict(r)
    d["measures"] = json.loads(d["measures"])
    d["summary"] = json.loads(d["summary"])
    d["measure_labels"] = [BY_ID[m]["label"] for m in d["measures"] if m in BY_ID]
    return d


@router.post("/plans", status_code=201)
def create_plan(body: PlanBody, user: dict = Depends(get_current_user)):
    with connect() as con:
        b = _building(con, user, body.building_id)
        a = roi.get_assumptions(con)
        try:
            sim = heatfix.simulate(con, body.building_id, body.measures, a["t_ref_c"])
        except heatfix.FixError as e:
            raise HTTPException(422, str(e))
        ov = heatfix.cost_overrides(con)
        fin = roi.evaluate(b, body.measures, sim["baseline"], sim["with_fix"], a, {m: heatfix.unit_cost(con, m, ov)[:3] for m in body.measures})
        summary = {"baseline": {k: sim["baseline"][k] for k in ("shift_mean_wbgt", "peak_wbgt", "shift_hours_high_or_worse", "worker_hours_high_or_worse")},
                   "with_fix": {k: sim["with_fix"][k] for k in ("shift_mean_wbgt", "peak_wbgt", "shift_hours_high_or_worse", "worker_hours_high_or_worse")},
                   "capex": fin["capex"], "npv_low": fin["cases"]["low"]["npv"], "npv_central": fin["cases"]["central"]["npv"],
                   "npv_high": fin["cases"]["high"]["npv"], "payback_years": fin["cases"]["central"]["payback_years"],
                   "annual_worker_hours_high_avoided": fin["annual_worker_hours_high_avoided"],
                   "data_class": "SIMULATED ESTIMATE (snapshot at save time)"}
        pid = con.execute("INSERT INTO fix_plans (name, building_id, measures, source, budget_run_id, summary, notes, created_by, created_at) "
                          "VALUES (?,?,?,?,?,?,?,?,?)", (body.name.strip(), body.building_id, json.dumps(body.measures), body.source,
                                                         body.budget_run_id, json.dumps(summary), body.notes, user["email"], iso(now_utc()))).lastrowid
        audit(con, user, "plan_create", "plan", pid, {"building_id": body.building_id, "measures": body.measures, "capex": fin["capex"]})
        return _plan(con.execute("SELECT * FROM fix_plans WHERE id=?", (pid,)).fetchone())


@router.get("/plans")
def list_plans(building_id: str | None = Query(None, max_length=12), user: dict = Depends(get_current_user)):
    with connect() as con:
        sql, args = "SELECT * FROM fix_plans WHERE 1=1", []
        if building_id:
            check_building(user, building_id)
            sql += " AND building_id=?"
            args.append(building_id)
        rows = [_plan(r) for r in con.execute(sql + " ORDER BY id DESC", args)]
    return [p for p in rows if user["role"] == "admin" or p["building_id"] in user["building_ids"]]


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: int, user: dict = Depends(require_admin)):
    with connect() as con:
        r = con.execute("SELECT * FROM fix_plans WHERE id=?", (plan_id,)).fetchone()
        if r is None:
            raise HTTPException(404, "Plan not found")
        con.execute("DELETE FROM fix_plans WHERE id=?", (plan_id,))
        audit(con, user, "plan_delete", "plan", plan_id, {"name": r["name"], "building_id": r["building_id"]})
    return {"ok": True}
