"""HeatSense data sources: which kinds of data exist for a building, and KINFRA real-data mode."""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.data.demo_estate import ROOF_TYPES
from app.db import connect
from app.services import iot, kinfra_sense, simrun
from app.services.auth import check_building, get_current_user

router = APIRouter(prefix="/heatsense", tags=["HeatSense sources"])


@router.get("/sources/{building_id}")
def sources(building_id: str, user: dict = Depends(get_current_user)):
    check_building(user, building_id)
    devs = [d for d in iot.list_devices() if d["building_id"] == building_id]
    ml = {"available": False, "reason": "No promoted model"}
    try:
        from app.ml import registry
        m = registry.promoted("indoor_surrogate")
        if m:
            ml = {"available": True, "model": f"{m['name']} v{m['version']}", "label": "ML ESTIMATE (surrogate of the physics model)",
                  "test_mae_vs_physics": m["card"]["metrics"]["test"]["mae_t_in"]}
    except Exception as e:  # noqa: BLE001
        ml = {"available": False, "reason": str(e)}
    ornl = {"available": False, "reason": "No ORNL model trained yet (Admin → ML models)"}
    try:
        from app.ml import registry
        o = registry.promoted("indoor_empirical_ornl_hvac") or registry.promoted("indoor_empirical_ornl") or \
            next(iter(registry.list_models("indoor_empirical_ornl_hvac") + registry.list_models("indoor_empirical_ornl")), None)
        if o:
            ornl = {"available": True, "model": f"{o['name']} v{o['version']} ({o['status']})",
                    "data_class": "ORNL REFERENCE EXPERIMENT: measured office building (USA). Not this building, not KINFRA."}
    except Exception as e:  # noqa: BLE001
        ornl = {"available": False, "reason": str(e)}
    with connect() as con:
        cur = simrun.cursor(con)
    return {"building_id": building_id, "plant_clock": cur,
            "sources": [
                {"id": "synthetic", "label": "Simulation (synthetic weather)", "available": True,
                 "data_class": "SIMULATED: thermal model on synthetic weather for a fictional building"},
                {"id": "ml", "label": "ML estimate", **ml},
                {"id": "iot", "label": "Sensors", "available": bool(devs), "devices": devs,
                 "reason": None if devs else "No sensor is registered for this building",
                 "note": "Sensor readings use real time, not the simulated plant clock."},
                {"id": "ornl", "label": "ORNL reference (measured office)", **ornl},
            ]}


@router.get("/kinfra")
def kinfra(source: str = Query("live", pattern="^(live|sample)$"), roof_type: str | None = None,
           ach: float | None = Query(None, ge=0.5, le=30), machine_w_m2: float | None = Query(None, ge=0, le=150),
           workers: int | None = Query(None, ge=0, le=500), height_m: float | None = Query(None, ge=3, le=20),
           user: dict = Depends(get_current_user)):
    if roof_type and roof_type not in ROOF_TYPES:
        raise HTTPException(422, "Unknown roof type")
    try:
        return kinfra_sense.estimate(source, {"roof_type": roof_type, "ach": ach, "machine_w_m2": machine_w_m2, "workers": workers, "height_m": height_m})
    except kinfra_sense.SenseError as e:
        raise HTTPException(422, str(e))
