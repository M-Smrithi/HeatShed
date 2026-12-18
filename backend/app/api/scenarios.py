"""Demo Scenario Controller API. Admin only (enforced here, not just hidden in the UI)."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.db import connect
from app.services import scenarios
from app.services.auth import audit, get_current_user, require_admin

router = APIRouter(prefix="/scenarios", tags=["scenarios (simulated)"])


class StartBody(BaseModel):
    kind: Literal["normal", "rising", "heatwave", "high_risk_building", "critical", "custom"]
    duration_hours: int | None = Field(None, ge=6, le=240)
    building_id: str | None = Field(None, max_length=12)
    temp_offset_c: float | None = Field(None, ge=-3, le=8)
    dewpoint_offset_c: float | None = Field(None, ge=-3, le=3)
    solar_factor: float | None = Field(None, ge=0.5, le=1.3)
    ach: float | None = Field(None, ge=0.5, le=30)
    machine_factor: float | None = Field(None, ge=0.5, le=2.0)


def _err(e):
    raise HTTPException(e.status, str(e))


@router.get("/active")
def active(user: dict = Depends(get_current_user)):
    """Everyone may see whether a SIMULATED scenario is running (the banner needs it)."""
    sc = scenarios.active()
    return {"active": sc and {k: sc[k] for k in ("id", "kind", "label", "start_sim_ts", "end_sim_ts", "provenance")}}


@router.get("")
def catalogue(user: dict = Depends(require_admin)):
    return scenarios.catalogue()


@router.post("/start")
def start(body: StartBody, user: dict = Depends(require_admin)):
    params = body.model_dump(exclude_none=True)
    kind = params.pop("kind")
    try:
        sc = scenarios.start(kind, params, user)
    except scenarios.ScenarioError as e:
        _err(e)
    with connect() as con:
        audit(con, user, "scenario_start", "scenario", sc["id"], {"kind": kind, **params})
    return sc


@router.post("/stop")
def stop(user: dict = Depends(require_admin)):
    try:
        r = scenarios.stop(user)
    except scenarios.ScenarioError as e:
        _err(e)
    with connect() as con:
        audit(con, user, "scenario_stop", "scenario", r["stopped"], r)
    return r


@router.get("/{run_id}/compare")
def compare(run_id: int, user: dict = Depends(require_admin)):
    r = scenarios.compare(run_id)
    if r is None:
        raise HTTPException(404, "Scenario run not found")
    return r
