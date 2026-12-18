"""Milestone 6: HeatAction work orders."""
from app.db import connect


def _uninstall(bid):
    """Test cleanup: remove installed measures and rebuild the building's whole series."""
    from app.services import simrun
    with connect() as con:
        con.execute("UPDATE buildings SET retrofits='[]' WHERE id=?", (bid,))
        simrun.resimulate(con, [bid], None, overrides={}, provenance=None)


def _plan(c, bid="B-12", measures=("cool_roof", "exhaust_fans")):
    return c.post("/api/plans", json={"name": f"{bid} test plan", "building_id": bid, "measures": list(measures)}).json()


def test_full_lifecycle_with_twin_verification(fresh, manager):
    plan = _plan(fresh)
    mgr = manager.get("/api/auth/me").json()
    r = fresh.post("/api/actions", json={"building_id": "B-12", "plan_id": plan["id"], "priority": "high",
                                         "assignee_id": mgr["id"], "due_date": "2026-03-20"})
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["measures"] == ["cool_roof", "exhaust_fans"] and a["expected"]["shift_mean_wbgt_drop"] > 1
    assert a["estimated_cost"] > 0 and a["status"] == "todo"
    assert any(n["title"].startswith(f"Work order #{a['id']}") for n in manager.get("/api/notifications").json()["items"])
    assert fresh.get("/api/plans").json()[0]["status"] == "in_action"
    # manager does the work
    assert manager.post(f"/api/actions/{a['id']}/transition", json={"action": "complete"}).status_code == 409   # not started
    assert manager.post(f"/api/actions/{a['id']}/transition", json={"action": "block"}).status_code == 422      # needs reason
    manager.post(f"/api/actions/{a['id']}/transition", json={"action": "block", "reason": "Waiting for the coating supplier"})
    manager.post(f"/api/actions/{a['id']}/transition", json={"action": "start"})
    manager.post(f"/api/actions/{a['id']}/comments", json={"body": "Coating applied on the east half."})
    before = fresh.get("/api/buildings/B-12/readings", params={"scope": "all"}).json()["readings"]
    cur = fresh.get("/api/sim/state").json()["cursor_ts"]
    d = manager.post(f"/api/actions/{a['id']}/transition", json={"action": "complete", "apply_to_model": True}).json()
    assert d["status"] == "done" and d["applied_to_model"] and d["completed_by"] == "manager@heatshed.demo"
    after = fresh.get("/api/buildings/B-12/readings", params={"scope": "all"}).json()["readings"]
    assert [r for r in after if r["ts"] <= cur] == [r for r in before if r["ts"] <= cur]     # history kept
    assert max(r["wbgt_est"] for r in after if r["ts"] > cur) < max(r["wbgt_est"] for r in before if r["ts"] > cur)
    opts = {o["id"]: o for o in fresh.get("/api/fix/options/B-12").json()["options"]}
    assert opts["cool_roof"]["reason"] == "Already installed" and "Alternative already installed" in opts["evaporative"]["reason"]
    # verification: manager cannot verify; not enough hours yet
    assert manager.post(f"/api/actions/{a['id']}/transition", json={"action": "verify"}).status_code == 403
    assert fresh.post(f"/api/actions/{a['id']}/transition", json={"action": "verify"}).status_code == 409
    fresh.post("/api/sim/advance", json={"hours": 48})
    chk = fresh.get(f"/api/actions/{a['id']}/verification").json()
    assert chk["state"] == "pass" and chk["observed_drop"] > 0 and "SIMULATED" in chk["data_class"]
    v = fresh.post(f"/api/actions/{a['id']}/transition", json={"action": "verify", "reason": "Twin check passed"}).json()
    assert v["status"] == "verified" and v["verified_by"] == "admin@heatshed.demo" and v["verification"]["check"]["state"] == "pass"
    r = fresh.post(f"/api/actions/{a['id']}/transition", json={"action": "reopen", "reason": "Coating peeling"}).json()
    assert r["status"] == "reopened" and r["verification"] is None
    types = [e["type"] for e in r["events"]]
    assert types[:2] == ["created", "blocked"] and {"in_progress", "done", "verified", "reopened"} <= set(types)
    assert all(e["user_email"] for e in r["events"])
    _uninstall("B-12")


def test_control_action_from_alert_and_overdue(fresh, manager):
    fresh.post("/api/sim/advance", json={"hours": 8})
    al = next(a for a in fresh.get("/api/alerts", params={"status": "open"}).json() if a["building_id"] in ("B-12", "B-06", "B-13"))
    d = manager.post("/api/actions", json={"building_id": al["building_id"], "alert_id": al["id"], "due_date": "2026-03-16"}).json()
    assert d["kind"] == "control" and "drinking water" in d["description"] and d["overdue"] is True
    assert any(x["id"] == d["id"] for x in manager.get("/api/actions", params={"overdue": True}).json())
    s = manager.get("/api/actions/summary").json()
    assert s["overdue"] >= 1 and s["open"] >= 1
    # manual verification of a non-retrofit
    manager.post(f"/api/actions/{d['id']}/transition", json={"action": "start"})
    manager.post(f"/api/actions/{d['id']}/transition", json={"action": "complete"})
    assert fresh.get(f"/api/actions/{d['id']}/verification").json()["state"] == "manual"
    v = fresh.post(f"/api/actions/{d['id']}/transition", json={"action": "verify", "reason": "Checked on site"}).json()
    assert v["verification"]["manual"] is True and v["overdue"] is False


def test_permissions(fresh, manager):
    mgr = manager.get("/api/auth/me").json()
    admin = fresh.get("/api/auth/me").json()
    assert manager.post("/api/actions", json={"building_id": "B-01", "title": "Not mine"}).status_code == 403
    assert manager.post("/api/actions", json={"building_id": "B-12", "title": "x", "assignee_id": admin["id"]}).status_code == 403
    d = fresh.post("/api/actions", json={"building_id": "B-01", "title": "Fix louvres"}).json()
    assert manager.get(f"/api/actions/{d['id']}").status_code == 403
    assert all(x["building_id"] in mgr["building_ids"] for x in manager.get("/api/actions").json())
    m = manager.post("/api/actions", json={"building_id": "B-12", "title": "Water stations"}).json()
    assert manager.post(f"/api/actions/{m['id']}/transition", json={"action": "cancel", "reason": "dup"}).status_code == 403
    assert fresh.post(f"/api/actions/{m['id']}/transition", json={"action": "cancel", "reason": "Duplicate"}).json()["status"] == "cancelled"
    assert fresh.patch(f"/api/actions/{m['id']}", json={"priority": "high"}).status_code == 409
    assert fresh.post("/api/actions", json={"building_id": "B-12", "measures": ["exhaust_fans", "evaporative"]}).status_code == 422
    assert fresh.patch(f"/api/actions/{d['id']}", json={"due_date": "20-03-2026"}).status_code == 422
    # assigning to a manager who does not look after that building
    assert fresh.patch(f"/api/actions/{d['id']}", json={"assignee_id": mgr["id"]}).status_code == 422


def test_demo_reset_keeps_installed_measures_consistent(fresh):
    plan = _plan(fresh, "B-06", ("cool_roof",))
    a = fresh.post("/api/actions", json={"building_id": "B-06", "plan_id": plan["id"]}).json()
    fresh.post(f"/api/actions/{a['id']}/transition", json={"action": "start"})
    fresh.post(f"/api/actions/{a['id']}/transition", json={"action": "complete", "apply_to_model": True})
    fresh.post("/api/sim/reset")
    start = fresh.get("/api/sim/state").json()["demo_start_ts"]
    rs = fresh.get("/api/buildings/B-06/readings", params={"scope": "all"}).json()["readings"]
    with connect() as con:
        base = [dict(r) for r in con.execute("SELECT ts, wbgt_est FROM readings_baseline WHERE building_id='B-06' AND ts>? ORDER BY ts", (start,))]
    assert [r["wbgt_est"] for r in rs if r["ts"] > start] == [r["wbgt_est"] for r in base]
    _uninstall("B-06")


def test_admin_can_clear_installed_measures(fresh, manager):
    plan = _plan(fresh, "B-14", ("cool_roof",))
    a = fresh.post("/api/actions", json={"building_id": "B-14", "plan_id": plan["id"]}).json()
    fresh.post(f"/api/actions/{a['id']}/transition", json={"action": "start"})
    fresh.post(f"/api/actions/{a['id']}/transition", json={"action": "complete", "apply_to_model": True})
    with_fix = fresh.get("/api/buildings/B-14/readings", params={"scope": "all"}).json()["readings"]
    assert manager.post("/api/admin/buildings/B-14/clear-retrofits").status_code == 403
    r = fresh.post("/api/admin/buildings/B-14/clear-retrofits").json()
    assert r["removed"] == ["cool_roof"] and r["retrofits"] == []
    after = fresh.get("/api/buildings/B-14/readings", params={"scope": "all"}).json()["readings"]
    assert max(x["t_in"] for x in after) > max(x["t_in"] for x in with_fix)
    assert fresh.post("/api/admin/buildings/B-14/clear-retrofits").status_code == 409
