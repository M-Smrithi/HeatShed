from fastapi import APIRouter, Depends

from app.db import connect
from app.schemas import AdvanceRequest
from app.services import heatalert
from app.services.auth import audit, get_current_user, require_admin

router = APIRouter(prefix="/sim", tags=["simulation clock"])


@router.get("/state")
def state(user: dict = Depends(get_current_user)):
    with connect() as con:
        return dict(con.execute("SELECT * FROM sim_state WHERE id=1").fetchone())


@router.post("/advance")
def advance(req: AdvanceRequest, user: dict = Depends(require_admin)):
    """Admin only. Move the simulated clock forward; new readings are checked by HeatAlert."""
    r = heatalert.advance(req.hours)
    if req.hours >= 6:  # single-hour steps (play mode) are not logged, to keep the audit trail readable
        with connect() as con:
            audit(con, user, "sim_advance", "simulation", None, {"hours": req.hours, "to": r["to_ts"]})
    return r


@router.post("/reset")
def reset(user: dict = Depends(require_admin)):
    """Admin only. Demo reset: stop any scenario, restore the baseline simulated world,
    rewind to the demo start time and rebuild alert history."""
    from app.services import scenarios
    scenarios.reset_world()
    heatalert.reset_and_replay_to_demo_start()
    with connect() as con:
        audit(con, user, "sim_reset", "simulation")
        return dict(con.execute("SELECT * FROM sim_state WHERE id=1").fetchone())
