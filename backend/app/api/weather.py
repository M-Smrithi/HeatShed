"""Real-weather API for the KINFRA study area. Separate from the simulated demo-estate weather."""
from fastapi import APIRouter, Depends, Query

from app.db import connect
from app.services import weather
from app.services.auth import audit, get_current_user, require_admin

router = APIRouter(prefix="/weather", tags=["weather (real data)"])


@router.get("/kinfra")
def kinfra(source: str = Query("live", pattern="^(live|sample)$"), user: dict = Depends(get_current_user)):
    """source=live: last successful Open-Meteo fetch with its age, or available=false with the error.
    source=sample: bundled example data, always labelled SAMPLE. Never mixed."""
    return weather.get_kinfra_weather(source)


@router.get("/status")
def status(user: dict = Depends(get_current_user)):
    return weather.status()


@router.post("/refresh")
def refresh(include_history: bool = False, user: dict = Depends(require_admin)):
    r = {"open_meteo": weather.refresh_live()}
    if include_history:
        r["nasa_power"] = weather.refresh_history()
    with connect() as con:
        audit(con, user, "weather_refresh", "weather", None, r)
    return r
