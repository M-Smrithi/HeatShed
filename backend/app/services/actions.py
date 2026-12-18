"""HeatAction: turn decisions (saved plans, alerts) into tracked work orders.

Lifecycle   todo → in_progress → (blocked ↔ in_progress) → done → verified
            done / verified → reopened → in_progress …        any open state → cancelled (Admin)
Dates       due dates and "overdue" use the PLANT CLOCK (simulated time), like alerts.
Apply       Completing a retrofit can record its measures as installed on the building. The
            digital twin then re-runs from the plant clock with the measures in place
            (history before that moment is kept).
Verify      Admin only. For applied retrofits HeatShed compares the shift-hour WBGT estimate
            after installation with a counterfactual run of the same building WITHOUT the
            measures over the same simulated hours. It is a SIMULATED check of the twin; on a
            real site this step needs sensor readings before and after.
"""
import json
from datetime import timedelta

import numpy as np

from app.data.demo_estate import SHIFT
from app.data.interventions import BY_ID
from app.db import connect, parse_ts, ts_str
from app.services import heatalert, heatfix, simrun
from app.thermal import model, weather as wgen

STATUSES = ("todo", "in_progress", "blocked", "done", "verified", "reopened", "cancelled")
OPEN = ("todo", "in_progress", "blocked", "reopened")
PRIORITIES = ("low", "medium", "high", "critical")
VERIFY_MIN_SHIFT_HOURS = 18
VERIFY_PASS_RATIO = 0.5
KIND_ACTIONS = {
    "control": ["Move heavy tasks to the cooler morning hours", "Add rest breaks in a cooler area",
                "Put drinking water within 30 m of every workstation", "Watch new and returning workers closely"],
}


class ActionError(ValueError):
    def __init__(self, msg, status=422):
        super().__init__(msg)
        self.status = status


def _now():
    from app.services.auth import iso, now_utc
    return iso(now_utc())


def _event(con, aid, typ, detail, user=None, reason=None):
    con.execute("INSERT INTO action_events (action_id, ts, sim_ts, type, detail, user_email, reason) VALUES (?,?,?,?,?,?,?)",
                (aid, _now(), simrun.cursor(con), typ, detail, user["email"] if user else None, reason))


def plant_date(con):
    return simrun.cursor(con)[:10]


def _dict(con, r):
    d = dict(r)
    d["measures"] = json.loads(d["measures"] or "[]")
    d["measure_labels"] = [BY_ID[m]["label"] for m in d["measures"] if m in BY_ID]
    d["expected"] = json.loads(d["expected"]) if d["expected"] else None
    d["verification"] = json.loads(d["verification"]) if d["verification"] else None
    d["retrofits_before"] = json.loads(d["retrofits_before"]) if d["retrofits_before"] else None
    d["applied_to_model"] = bool(d["applied_to_model"])
    today = plant_date(con)
    d["overdue"] = bool(d["due_date"] and d["status"] in OPEN and d["due_date"] < today)
    d["plant_date"] = today
    a = con.execute("SELECT id, name, email FROM users WHERE id=?", (d["assignee_id"],)).fetchone() if d["assignee_id"] else None
    d["assignee"] = dict(a) if a else None
    b = con.execute("SELECT name, is_active FROM buildings WHERE id=?", (d["building_id"],)).fetchone()
    d["building_name"] = b["name"] if b else d["building_id"]
    return d


def get(con, aid, full=True):
    r = con.execute("SELECT * FROM actions WHERE id=?", (aid,)).fetchone()
    if r is None:
        return None
    d = _dict(con, r)
    if full:
        d["events"] = [dict(e) for e in con.execute("SELECT * FROM action_events WHERE action_id=? ORDER BY id", (aid,))]
        d["comments"] = [dict(c) for c in con.execute("SELECT * FROM action_comments WHERE action_id=? ORDER BY id", (aid,))]
        if d["plan_id"]:
            p = con.execute("SELECT id, name, summary FROM fix_plans WHERE id=?", (d["plan_id"],)).fetchone()
            d["plan"] = {"id": p["id"], "name": p["name"], "summary": json.loads(p["summary"])} if p else None
    return d


def list_actions(building_ids=None, status=None, priority=None, building_id=None, assignee_id=None, overdue=None, q=None):
    with connect() as con:
        sql, args = "SELECT * FROM actions WHERE 1=1", []
        if building_ids is not None:
            if not building_ids:
                return []
            sql += f" AND building_id IN ({','.join('?' * len(building_ids))})"
            args += list(building_ids)
        if status == "open":
            sql += f" AND status IN ({','.join('?' * len(OPEN))})"
            args += list(OPEN)
        elif status:
            sql += " AND status=?"
            args.append(status)
        for col, v in (("priority", priority), ("building_id", building_id), ("assignee_id", assignee_id)):
            if v:
                sql += f" AND {col}=?"
                args.append(v)
        if q:
            sql += " AND (title LIKE ? OR building_id LIKE ? OR CAST(id AS TEXT)=?)"
            args += [f"%{q}%", f"%{q}%", q.lstrip("#")]
        rows = [_dict(con, r) for r in con.execute(sql + " ORDER BY CASE priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
                                                         "WHEN 'medium' THEN 2 ELSE 3 END, COALESCE(due_date,'9999'), id", args)]
    if overdue:
        rows = [r for r in rows if r["overdue"]]
    return rows


def summary(building_ids=None):
    rows = list_actions(building_ids)
    c = {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}
    return {**c, "open": sum(c[s] for s in OPEN), "overdue": sum(1 for r in rows if r["overdue"]), "total": len(rows),
            "awaiting_verification": c["done"]}


def _check_assignee(con, user, assignee_id, building_id):
    if assignee_id is None:
        return
    u = con.execute("SELECT id, role, is_active FROM users WHERE id=?", (assignee_id,)).fetchone()
    if u is None or not u["is_active"]:
        raise ActionError("Assignee not found")
    if user["role"] != "admin" and assignee_id != user["id"]:
        raise ActionError("Facility Managers can only assign work to themselves.", 403)
    if u["role"] == "manager" and not con.execute("SELECT 1 FROM building_assignments WHERE user_id=? AND building_id=?",
                                                  (assignee_id, building_id)).fetchone():
        raise ActionError("That Facility Manager is not assigned to this building.")


def _notify_assignee(con, d, user, why):
    if d["assignee_id"] and d["assignee_id"] != user["id"]:
        heatalert._notify(con, [d["assignee_id"]], simrun.cursor(con), "action", d["priority"] if d["priority"] in ("high", "critical") else None,
                          f"Work order #{d['id']} {why}: {d['title']}", f"{d['building_id']} · due {d['due_date'] or 'no date'}",
                          f"/heataction?action={d['id']}")


def create(user, v: dict):
    with connect() as con:
        b = con.execute("SELECT * FROM buildings WHERE id=?", (v["building_id"],)).fetchone()
        if b is None:
            raise ActionError("Building not found", 404)
        if not b["is_active"]:
            raise ActionError("This building is archived", 409)
        measures = list(v.get("measures") or [])
        plan = None
        if v.get("plan_id"):
            plan = con.execute("SELECT * FROM fix_plans WHERE id=?", (v["plan_id"],)).fetchone()
            if plan is None or plan["building_id"] != v["building_id"]:
                raise ActionError("Plan not found for this building")
            measures = measures or json.loads(plan["measures"])
        if v.get("alert_id"):
            a = con.execute("SELECT building_id FROM alerts WHERE id=?", (v["alert_id"],)).fetchone()
            if a is None or a["building_id"] != v["building_id"]:
                raise ActionError("Alert not found for this building")
        kind = "retrofit" if measures else (v.get("kind") or "control")
        expected, cost = None, v.get("estimated_cost")
        if measures:
            bd = heatfix.get_building(con, v["building_id"])
            try:
                heatfix.validate(bd, measures)
            except heatfix.FixError as e:
                raise ActionError(str(e))
            sim = heatfix.simulate(con, v["building_id"], measures)
            ov = heatfix.cost_overrides(con)
            cost = cost if cost is not None else sum(BY_ID[m]["qty"](bd)[0] * heatfix.unit_cost(con, m, ov)[1] for m in measures)
            expected = {"shift_mean_wbgt_drop": round(sim["baseline"]["shift_mean_wbgt"] - sim["with_fix"]["shift_mean_wbgt"], 2),
                        "worker_hours_high_avoided_month": sim["baseline"]["worker_hours_high_or_worse"] - sim["with_fix"]["worker_hours_high_or_worse"],
                        "source": "HeatFix on the reference hot month (simulated)"}
        _check_assignee(con, user, v.get("assignee_id"), v["building_id"])
        title = (v.get("title") or "").strip() or (f"Install {' + '.join(BY_ID[m]['label'].lower() for m in measures)}" if measures
                                                 else "Heat controls for current alert")
        desc = v.get("description")
        if kind == "control" and not desc:
            desc = "\n".join(f"- {x}" for x in KIND_ACTIONS["control"])
        now = _now()
        aid = con.execute(
            "INSERT INTO actions (building_id, plan_id, alert_id, title, description, kind, measures, priority, status, assignee_id, due_date, "
            "estimated_cost, expected, created_by, created_at, created_sim_ts, updated_at) VALUES (?,?,?,?,?,?,?,?, 'todo', ?,?,?,?,?,?,?,?)",
            (v["building_id"], v.get("plan_id"), v.get("alert_id"), title, desc, kind, json.dumps(measures), v.get("priority") or "medium",
             v.get("assignee_id"), v.get("due_date"), cost, json.dumps(expected) if expected else None, user["email"], now,
             simrun.cursor(con), now)).lastrowid
        _event(con, aid, "created", f"Created by {user['name']}" + (f" from plan #{v['plan_id']}" if v.get("plan_id") else "")
               + (f" from alert #{v['alert_id']}" if v.get("alert_id") else ""), user)
        if plan is not None:
            con.execute("UPDATE fix_plans SET status='in_action' WHERE id=?", (plan["id"],))
        d = get(con, aid)
        _notify_assignee(con, d, user, "assigned to you")
        return d


EDITABLE = ("title", "description", "priority", "due_date", "assignee_id")


def update(aid, user, v: dict):
    with connect() as con:
        d = get(con, aid, full=False)
        if d is None:
            raise ActionError("Work order not found", 404)
        if d["status"] in ("verified", "cancelled"):
            raise ActionError("Closed work orders cannot be edited. Reopen it first.", 409)
        if "assignee_id" in v:
            _check_assignee(con, user, v["assignee_id"], d["building_id"])
        ch = {k: v[k] for k in EDITABLE if k in v and v[k] != d[k]}
        if not ch:
            return get(con, aid)
        con.execute(f"UPDATE actions SET {', '.join(f'{k}=?' for k in ch)}, updated_at=? WHERE id=?", (*ch.values(), _now(), aid))
        _event(con, aid, "edited", ", ".join(f"{k} → {ch[k]}" for k in ch), user)
        d2 = get(con, aid)
        if "assignee_id" in ch:
            _notify_assignee(con, d2, user, "assigned to you")
        return d2


ALLOWED = {
    "start": ("todo", "reopened", "blocked"),
    "block": ("todo", "in_progress", "reopened"),
    "complete": ("in_progress",),
    "verify": ("done",),
    "reopen": ("done", "verified"),
    "cancel": OPEN,
}
TARGET = {"start": "in_progress", "block": "blocked", "complete": "done", "verify": "verified", "reopen": "reopened", "cancel": "cancelled"}


def transition(aid, user, action, reason=None, apply_to_model=False, verify_pass=None):
    if action not in ALLOWED:
        raise ActionError("Unknown action")
    if action in ("verify", "cancel") and user["role"] != "admin":
        raise ActionError("Only an Admin can verify or cancel work orders.", 403)
    if action in ("block", "reopen", "cancel") and not (reason or "").strip():
        raise ActionError(f"Please give a reason to {action} this work order.")
    with connect() as con:
        d = get(con, aid, full=False)
        if d is None:
            raise ActionError("Work order not found", 404)
        if d["status"] not in ALLOWED[action]:
            raise ActionError(f"Cannot {action} a work order that is '{d['status']}'.", 409)
        now, sim = _now(), simrun.cursor(con)
        sets = {"status": TARGET[action], "updated_at": now}
        detail = {"start": "Work started", "block": "Blocked", "complete": "Marked complete", "verify": "Verified",
                  "reopen": "Reopened", "cancel": "Cancelled"}[action]
        if action == "start" and not d["started_at"]:
            sets["started_at"] = now
        if action == "start":
            sets["blocked_reason"] = None
        if action == "block":
            sets["blocked_reason"] = reason
        if action == "complete":
            sets.update(completed_at=now, completed_sim_ts=sim, completed_by=user["email"])
            if apply_to_model and d["measures"]:
                if d["applied_to_model"]:
                    raise ActionError("Already applied to the building model.", 409)
                b = heatfix.get_building(con, d["building_id"])
                try:
                    heatfix.validate(b, d["measures"])
                except heatfix.FixError as e:
                    raise ActionError(f"Cannot apply: {e}")
                before = b["retrofits"]
                con.execute("UPDATE buildings SET retrofits=? WHERE id=?", (json.dumps(before + d["measures"]), d["building_id"]))
                simrun.resimulate(con, [d["building_id"]], sim)
                sets.update(applied_to_model=1, retrofits_before=json.dumps(before))
                detail += f"; measures recorded as installed and the twin re-run from {sim[8:10]}-{sim[5:7]}-{sim[0:4]} {sim[11:16]}"
        if action == "verify":
            check = verification_check(con, d) if d["applied_to_model"] else None
            if check and check["state"] == "insufficient":
                raise ActionError(check["message"], 409)
            if verify_pass is False or (check and check["state"] == "fail" and verify_pass is not True):
                raise ActionError("The check did not meet expectations. Reopen the work order, or confirm verification "
                                  "explicitly with a reason if site evidence supports it.", 409)
            if check and check["state"] == "fail" and not (reason or "").strip():
                raise ActionError("Overriding a failed check needs a reason.")
            sets.update(verified_at=now, verified_by=user["email"],
                        verification=json.dumps({"check": check, "note": reason, "manual": check is None}))
            detail += " (simulated twin check passed)" if check and check["state"] == "pass" else \
                " (manual verification)" if check is None else " (failed check overridden)"
        if action == "reopen":
            sets.update(verified_at=None, verified_by=None, verification=None)
        con.execute(f"UPDATE actions SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?", (*sets.values(), aid))
        _event(con, aid, TARGET[action], detail, user, reason)
        out = get(con, aid)
        if action in ("reopen", "block"):
            admins, _ = heatalert._people_for_building(con, d["building_id"])
            heatalert._notify(con, [*admins, *([d["assignee_id"]] if d["assignee_id"] else [])], sim, "action", "high" if action == "reopen" else None,
                              f"Work order #{aid} {TARGET[action]}: {d['title']}", reason, f"/heataction?action={aid}")
        if action == "complete":
            admins, _ = heatalert._people_for_building(con, d["building_id"])
            heatalert._notify(con, admins, sim, "action", None, f"Work order #{aid} ready to verify", d["title"], f"/heataction?action={aid}")
        return out


def comment(aid, user, body):
    with connect() as con:
        if not con.execute("SELECT 1 FROM actions WHERE id=?", (aid,)).fetchone():
            raise ActionError("Work order not found", 404)
        con.execute("INSERT INTO action_comments (action_id, ts, sim_ts, user_id, user_name, user_email, body) VALUES (?,?,?,?,?,?,?)",
                    (aid, _now(), simrun.cursor(con), user["id"], user["name"], user["email"], body))
        return get(con, aid)


def _shift(t):
    return t.weekday() in SHIFT["workdays"] and SHIFT["start_hour"] <= t.hour < SHIFT["end_hour"]


def verification_check(con, d):
    """Compare readings after installation with the same building simulated without the measures."""
    start, cur = d["completed_sim_ts"], simrun.cursor(con)
    rows = [dict(r) for r in con.execute("SELECT ts, wbgt_est FROM readings WHERE building_id=? AND ts>? AND ts<=? ORDER BY ts",
                                         (d["building_id"], start, cur))]
    rows = [r for r in rows if _shift(parse_ts(r["ts"]))]
    if len(rows) < VERIFY_MIN_SHIFT_HOURS:
        return {"state": "insufficient", "shift_hours": len(rows),
                "message": f"Only {len(rows)} shift hours since installation; at least {VERIFY_MIN_SHIFT_HOURS} are needed. Advance the plant clock."}
    b = heatfix.get_building(con, d["building_id"])
    b_before = {**b, "retrofits": d["retrofits_before"] or []}
    w = simrun.weather_series(con, "weather")
    skip = wgen.SPINUP_DAYS * 24
    i_start = skip + int((parse_ts(start) - w["ts"][skip]) / timedelta(hours=1))
    i0 = max(0, i_start + 1 - simrun.SPINUP_H)
    sl = {k: v[i0:] for k, v in w.items()}
    out = model.simulate([b_before], sl)
    idx = {ts_str(t): k for k, t in enumerate(sl["ts"])}
    cf = np.array([out["wbgt_est"][idx[r["ts"]], 0] for r in rows])
    obs = np.array([r["wbgt_est"] for r in rows])
    drop = round(float(cf.mean() - obs.mean()), 2)
    exp = (d["expected"] or {}).get("shift_mean_wbgt_drop")
    ratio = drop / exp if exp else None
    state = "pass" if ratio is not None and ratio >= VERIFY_PASS_RATIO else "fail"
    return {"state": state, "shift_hours": len(rows), "window": [rows[0]["ts"], rows[-1]["ts"]],
            "observed_shift_mean_wbgt": round(float(obs.mean()), 2), "counterfactual_shift_mean_wbgt": round(float(cf.mean()), 2),
            "observed_drop": drop, "expected_drop": exp, "ratio": round(ratio, 2) if ratio is not None else None,
            "pass_rule": f"observed drop ≥ {int(VERIFY_PASS_RATIO * 100)}% of the HeatFix expectation",
            "data_class": "SIMULATED CHECK (digital twin vs the same twin without the measures). A real site needs sensor data before and after."}


def preview_verification(aid):
    with connect() as con:
        d = get(con, aid, full=False)
        if d is None:
            return None
        if not d["applied_to_model"]:
            return {"state": "manual", "message": "Not applied to the building model, so verification is a manual sign-off with a note."}
        return verification_check(con, d)
