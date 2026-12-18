"""HeatAlert API: building alerts with a full workflow, outdoor advisories, alert settings."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import connect
from app.schemas import AlertConfigUpdate, Workload
from app.services import heatalert
from app.services.auth import audit, check_building, get_current_user, require_admin

router = APIRouter(tags=["HeatAlert"])


class AckBody(BaseModel):
    by: str | None = Field(None, max_length=80, description="Ignored: the signed-in user is recorded")


class TransitionBody(BaseModel):
    action: Literal["assign", "escalate", "resolve", "reopen"]
    reason: str | None = Field(None, max_length=500)
    assignee_id: int | None = None


class CommentBody(BaseModel):
    body: str = Field(..., min_length=1, max_length=2000)


class SettingsUpdate(BaseModel):
    indoor_temp_medium: float | None = Field(None, ge=25, le=50)
    indoor_temp_high: float | None = Field(None, ge=25, le=55)
    indoor_temp_critical: float | None = Field(None, ge=25, le=60)
    outdoor_low_c: float | None = Field(None, ge=25, le=50)
    outdoor_medium_c: float | None = Field(None, ge=25, le=55)


def _scope(user):
    return None if user["role"] == "admin" else user["building_ids"]


def _get_checked(alert_id, user):
    a = heatalert.get_alert(alert_id)
    if a is None:
        raise HTTPException(404, "Alert not found")
    check_building(user, a["building_id"])
    return a


@router.get("/alerts")
def alerts(status: str | None = Query(None, pattern="^(open|closed)$"), building_id: str | None = None,
           workflow: str | None = Query(None, pattern="^(open|acknowledged|assigned|escalated|resolved|reopened|unresolved)$"),
           severity: str | None = Query(None, pattern="^(medium|high|critical)$"), q: str | None = Query(None, max_length=60),
           user: dict = Depends(get_current_user)):
    if building_id:
        check_building(user, building_id)
    return heatalert.list_alerts(status, building_id, _scope(user), workflow, severity, q)


@router.get("/alerts/summary")
def alert_summary(user: dict = Depends(get_current_user)):
    return heatalert.summary(_scope(user))


@router.get("/alerts/{alert_id}")
def alert(alert_id: int, user: dict = Depends(get_current_user)):
    return _get_checked(alert_id, user)


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge(alert_id: int, body: AckBody | None = None, user: dict = Depends(get_current_user)):
    a = _get_checked(alert_id, user)
    try:
        res = heatalert.acknowledge(alert_id, user["name"], user)
    except ValueError as e:
        raise HTTPException(409, str(e))
    with connect() as con:
        audit(con, user, "alert_acknowledge", "alert", alert_id, {"building_id": a["building_id"], "severity": res["severity"]})
    return res


@router.post("/alerts/{alert_id}/transition")
def transition(alert_id: int, body: TransitionBody, user: dict = Depends(get_current_user)):
    """assign / escalate / resolve / reopen. Resolve and reopen need a reason.
    Facility Managers may act on alerts for their own buildings; only Admins assign to other people."""
    a = _get_checked(alert_id, user)
    if body.action in ("resolve", "reopen", "escalate") and not (body.reason or "").strip():
        raise HTTPException(422, f"Please give a reason to {body.action} this alert.")
    if body.action == "assign":
        if body.assignee_id is None:
            raise HTTPException(422, "Choose who to assign the alert to.")
        if user["role"] != "admin" and body.assignee_id != user["id"]:
            raise HTTPException(403, "Facility Managers can only assign alerts to themselves.")
    try:
        res = heatalert.transition(alert_id, body.action, user, (body.reason or "").strip() or None, body.assignee_id)
    except ValueError as e:
        raise HTTPException(409, str(e))
    with connect() as con:
        audit(con, user, f"alert_{body.action}", "alert", alert_id,
              {"building_id": a["building_id"], "reason": body.reason, "assignee_id": body.assignee_id})
    return res


@router.post("/alerts/{alert_id}/comments", status_code=201)
def add_comment(alert_id: int, body: CommentBody, user: dict = Depends(get_current_user)):
    _get_checked(alert_id, user)
    return heatalert.comment(alert_id, user, body.body.strip())


@router.get("/alert-assignees/{building_id}")
def assignees(building_id: str, user: dict = Depends(get_current_user)):
    check_building(user, building_id)
    with connect() as con:
        rows = con.execute("SELECT DISTINCT u.id, u.name, u.email, u.role FROM users u LEFT JOIN building_assignments a ON a.user_id=u.id "
                           "WHERE u.is_active=1 AND (u.role='admin' OR a.building_id=?) ORDER BY u.role, u.name", (building_id,))
        return [dict(r) for r in rows]


@router.get("/advisories")
def advisories(user: dict = Depends(get_current_user)):
    import json
    with connect() as con:
        out = []
        for r in con.execute("SELECT * FROM advisories ORDER BY id DESC LIMIT 50"):
            d = dict(r)
            d["trigger"] = json.loads(d["trigger"])
            out.append(d)
        return out


@router.get("/alert-config")
def get_config(user: dict = Depends(get_current_user)):
    with connect() as con:
        cfg = heatalert.get_config(con)
        return {k: {**v, "thresholds": heatalert.thresholds(v)} for k, v in cfg.items()}


@router.put("/alert-config/{workload_class}")
def put_config(workload_class: Workload, body: AlertConfigUpdate, user: dict = Depends(require_admin)):
    values = body.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(422, "Provide at least one value to change")
    cfg = heatalert.update_config(workload_class, values)
    with connect() as con:
        audit(con, user, "alert_config_update", "alert_config", workload_class, values)
    return {**cfg, "thresholds": heatalert.thresholds(cfg),
            "note": "New thresholds apply from the current simulated time onward. Existing alerts are kept as they were."}


@router.get("/alert-settings")
def get_alert_settings(user: dict = Depends(get_current_user)):
    with connect() as con:
        s = heatalert.get_settings(con)
        notes = {r["key"]: r["note"] for r in con.execute("SELECT key, note FROM app_settings")}
    return {"values": s, "notes": notes}


@router.put("/alert-settings")
def put_alert_settings(body: SettingsUpdate, user: dict = Depends(require_admin)):
    values = body.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(422, "Provide at least one value to change")
    with connect() as con:
        merged = {**heatalert.get_settings(con), **values}
    if not merged["indoor_temp_medium"] < merged["indoor_temp_high"] < merged["indoor_temp_critical"]:
        raise HTTPException(422, "Indoor thresholds must increase: Medium < High < Critical.")
    if not merged["outdoor_low_c"] < merged["outdoor_medium_c"]:
        raise HTTPException(422, "Outdoor Low must be below outdoor Medium.")
    s = heatalert.update_settings(values)
    with connect() as con:
        audit(con, user, "alert_settings_update", "app_settings", None, values)
    return {"values": s}
