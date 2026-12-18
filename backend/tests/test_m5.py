"""Milestone 5: HeatFix, HeatROI, Budget Optimiser, saved plans."""
import numpy as np
import pytest

from app.data.demo_estate import building_records
from app.db import connect
from app.services import heatalert, heatfix
from app.thermal import model, weather


def test_new_model_parameters_leave_baseline_unchanged():
    b, w = building_records(), weather.generate()
    a = model.simulate(b, w)
    c = model.simulate(b, w, [{"solar_factor": 1.0, "evap_ach": 0.0}] * len(b))
    assert np.allclose(a["wbgt_est"], c["wbgt_est"]) and np.allclose(a["rh_in"], c["rh_in"])


def test_evaporative_cooling_adds_humidity():
    b, w = building_records()[:1], weather.generate()
    a = model.simulate(b, w)
    e = model.simulate(b, w, [{"evap_ach": 10, "evap_eff": 0.75}])
    assert e["t_in"].max() < a["t_in"].max() - 2          # much cooler air
    assert e["rh_in"].mean() > a["rh_in"].mean() + 5       # but more humid
    drop_t = a["t_in"].max() - e["t_in"].max()
    drop_w = a["wbgt_est"].max() - e["wbgt_est"].max()
    assert drop_w < drop_t                                 # so WBGT falls less than air temperature


def test_vectorised_levels_match_alert_engine(client):
    with connect() as con:
        cfg, s = heatalert.get_config(con)["moderate"], heatalert.get_settings(con)
    th = heatalert.thresholds(cfg)
    wb = np.linspace(26, 34, 33)
    ti = np.linspace(34, 45, 33)
    v = heatfix.levels(wb, ti, th, s)
    ref = [heatalert._levels({"wbgt_est": float(a), "t_in": float(b)}, cfg, s)[0] for a, b in zip(wb, ti)]
    assert list(v) == ref


def test_catalogue_and_options(client):
    cat = client.get("/api/fix/catalogue").json()
    assert {m["id"] for m in cat["measures"]} >= {"cool_roof", "underdeck_insulation", "exhaust_fans", "evaporative", "solar_canopy", "spot_fans"}
    assert "not quotations" in cat["source_note"].lower() or "Not quotations" in cat["source_note"]
    opts = {o["id"]: o for o in client.get("/api/fix/options/B-11").json()["options"]}
    assert not opts["cool_roof"]["applicable"] and "already" in opts["cool_roof"]["reason"]   # B-11 has a cool roof
    assert opts["spot_fans"]["modelled"] is False
    assert opts["exhaust_fans"]["capex"]["low"] < opts["exhaust_fans"]["capex"]["central"] < opts["exhaust_fans"]["capex"]["high"]


def test_heatfix_cool_roof_lowers_heat_and_reports_interaction(client):
    r = client.post("/api/fix/simulate", json={"building_id": "B-12", "measures": ["cool_roof", "exhaust_fans"]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["with_fix"]["shift_mean_wbgt"] < d["baseline"]["shift_mean_wbgt"] - 1
    assert d["with_fix"]["worker_hours_high_or_worse"] < d["baseline"]["worker_hours_high_or_worse"]
    assert len(d["singles"]) == 2 and d["notes"] and d["data_class"] == "SIMULATED ESTIMATE"
    assert d["series"][0]["ts"] == "2026-03-16T00:00" and len(d["series"]) == 144
    assert "no demo scenario" in d["reference_period"]


def test_heatfix_validation(client):
    bad = [(["cool_roof", "nope"], "Unknown"), (["spot_fans"], "not modelled"),
           (["exhaust_fans", "evaporative"], "alternatives"), (["underdeck_insulation", "radiant_barrier"], "alternatives")]
    for measures, msg in bad:
        r = client.post("/api/fix/simulate", json={"building_id": "B-12", "measures": measures})
        assert r.status_code == 422 and msg in r.text
    r = client.post("/api/fix/simulate", json={"building_id": "B-11", "measures": ["cool_roof"]})
    assert r.status_code == 422 and "does not apply" in r.text


def test_heatfix_ignores_running_scenario(fresh):
    before = fresh.post("/api/fix/simulate", json={"building_id": "B-12", "measures": ["cool_roof"]}).json()
    fresh.post("/api/scenarios/start", json={"kind": "critical", "duration_hours": 48})
    during = fresh.post("/api/fix/simulate", json={"building_id": "B-12", "measures": ["cool_roof"]}).json()
    fresh.post("/api/scenarios/stop")
    assert before["baseline"] == during["baseline"]


def test_roi_ranges_breakeven_and_no_double_counting(client):
    r = client.post("/api/roi/evaluate", json={"building_id": "B-12", "measures": ["cool_roof"]}).json()
    f = r["finance"]
    c = f["cases"]
    assert c["low"]["npv"] < c["central"]["npv"] < c["high"]["npv"]
    assert f["energy_net_per_year"] == 0                           # a coating uses and makes no electricity
    assert any("air-conditioning" in x for x in f["not_counted"])
    assert f["break_even_value_per_worker_shift"] is not None
    # at the break-even shift value the central NPV is about zero
    r2 = client.post("/api/roi/evaluate", json={"building_id": "B-12", "measures": ["cool_roof"],
                                                 "assumptions": {"value_per_worker_shift": f["break_even_value_per_worker_shift"]}}).json()
    assert abs(r2["finance"]["cases"]["central"]["npv"]) < 0.01 * f["capex"] + 500
    # replacements inside the horizon: a 7-year coating is paid again in year 7 of 10
    assert c["central"]["cashflows"][7] < c["central"]["cashflows"][6]
    pv = client.post("/api/roi/evaluate", json={"building_id": "B-08", "measures": ["solar_canopy"]}).json()["finance"]
    assert pv["kwh_generated_per_year"] > 0 and pv["energy_net_per_year"] > 0
    fans = client.post("/api/roi/evaluate", json={"building_id": "B-08", "measures": ["exhaust_fans"]}).json()["finance"]
    assert fans["energy_net_per_year"] < 0                        # fans cost electricity


def test_roi_assumption_validation_and_admin_only(client, manager):
    assert client.post("/api/roi/evaluate", json={"building_id": "B-12", "measures": ["cool_roof"],
                                                  "assumptions": {"slope_low_pct": 5}}).status_code == 422
    assert client.post("/api/roi/evaluate", json={"building_id": "B-12", "measures": ["cool_roof"],
                                                  "assumptions": {"bogus": 1}}).status_code == 422
    assert manager.put("/api/roi/assumptions", json={"discount_rate_pct": 12}).status_code == 403
    assert client.put("/api/roi/assumptions", json={"discount_rate_pct": 12}).json()["values"]["discount_rate_pct"] == 12
    client.put("/api/roi/assumptions", json={"discount_rate_pct": 10})


def test_catalogue_cost_edit_admin_only(client, manager):
    assert manager.put("/api/fix/catalogue/cool_roof", json={"central_unit_cost": 350}).status_code == 403
    cat = client.put("/api/fix/catalogue/cool_roof", json={"central_unit_cost": 350}).json()
    cr = next(m for m in cat["measures"] if m["id"] == "cool_roof")
    assert cr["unit_cost"]["central"] == 350 and cr["unit_cost"]["edited"]
    cat = client.put("/api/fix/catalogue/cool_roof", json={"central_unit_cost": None}).json()
    assert next(m for m in cat["measures"] if m["id"] == "cool_roof")["unit_cost"]["central"] == 300


def test_budget_optimiser_respects_budget_and_beats_or_matches_greedy(client):
    r = client.post("/api/budget/optimise", json={"budget_inr": 2000000, "objective": "exposure", "max_measures": 2})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["solver"] == "OR-Tools CP-SAT" and d["status"] in ("OPTIMAL", "FEASIBLE")
    assert d["totals"]["capex"] <= 2000000
    ids = [p["building_id"] for p in d["selected"]]
    assert len(ids) == len(set(ids))                                   # one package per building
    assert d["totals"]["objective_value"] >= d["greedy"]["totals"]["objective_value"]
    assert all(p["why"] for p in d["selected"])
    caps = [f["capex"] for f in d["frontier"]]
    vals = [f["objective_value"] for f in d["frontier"]]
    assert all(f["capex"] <= f["budget"] for f in d["frontier"]) and vals == sorted(vals)
    assert client.get(f"/api/budget/runs/{d['run_id']}").json()["totals"] == d["totals"]
    assert caps


def test_budget_objectives_and_scope(client, manager):
    for obj in ("npv", "high_risk_first"):
        d = client.post("/api/budget/optimise", json={"budget_inr": 800000, "objective": obj, "building_ids": ["B-02", "B-06", "B-12", "B-13"],
                                                      "max_measures": 1}).json()
        assert d["totals"]["capex"] <= 800000 and set(p["building_id"] for p in d["selected"]) <= {"B-02", "B-06", "B-12", "B-13"}
    assert manager.post("/api/budget/optimise", json={"budget_inr": 500000, "building_ids": ["B-01"]}).status_code == 403
    m = manager.post("/api/budget/optimise", json={"budget_inr": 500000, "max_measures": 1}).json()
    assert m["buildings_in_scope"] == len(manager.get("/api/auth/me").json()["building_ids"]) or m["buildings_in_scope"] > 0
    assert all(p["building_id"] in manager.get("/api/auth/me").json()["building_ids"] for p in m["selected"])
    assert manager.get(f"/api/budget/runs/{m['run_id']}").status_code == 200


def test_plans_and_permissions(client, manager):
    p = client.post("/api/plans", json={"name": "B-12 cool roof + fans", "building_id": "B-12", "measures": ["cool_roof", "exhaust_fans"]})
    assert p.status_code == 201, p.text
    plan = p.json()
    assert plan["summary"]["capex"] > 0 and plan["created_by"] == "admin@heatshed.demo"
    assert manager.post("/api/plans", json={"name": "Not mine", "building_id": "B-01", "measures": ["cool_roof"]}).status_code == 403
    assert manager.post("/api/fix/simulate", json={"building_id": "B-01", "measures": ["cool_roof"]}).status_code == 403
    assert any(x["id"] == plan["id"] for x in manager.get("/api/plans").json())          # B-12 is assigned to the manager
    assert manager.delete(f"/api/plans/{plan['id']}").status_code == 403
    assert client.delete(f"/api/plans/{plan['id']}").status_code == 200
    acts = [e["action"] for e in client.get("/api/admin/audit").json()["entries"]]
    assert "plan_create" in acts and "plan_delete" in acts


@pytest.mark.parametrize("bid", ["B-01", "B-05", "B-11", "B-15"])
def test_every_applicable_single_measure_simulates(client, bid):
    opts = client.get(f"/api/fix/options/{bid}").json()["options"]
    ids = [o["id"] for o in opts if o["applicable"] and o["modelled"]]
    for mid in ids:
        d = client.post("/api/fix/simulate", json={"building_id": bid, "measures": [mid]}).json()
        assert d["with_fix"]["peak_t_in"] <= d["baseline"]["peak_t_in"] + 0.05, (bid, mid)
