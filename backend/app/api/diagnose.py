from fastapi import APIRouter, Depends, HTTPException, Query

from app.services import heatdiagnose
from app.services.auth import check_building, get_current_user

router = APIRouter(tags=["HeatDiagnose"])


@router.get("/buildings/{building_id}/diagnosis")
def diagnosis(building_id: str, window_hours: int = Query(72, ge=24, le=720), user: dict = Depends(get_current_user)):
    d = heatdiagnose.diagnose(building_id, window_hours)
    if d is None:
        raise HTTPException(404, f"Building {building_id} not found")
    check_building(user, building_id)
    return d
