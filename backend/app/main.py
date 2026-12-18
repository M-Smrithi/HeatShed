"""HeatShed FastAPI application entry point.

Run from the backend folder:  uvicorn app.main:app --reload
"""
import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import ensure_seeded
from app.api import actions, admin, alerts, auth, buildings, copilot, heatsense, iot, ml, reports, diagnose, geo, health, heatfix, notifications, satellite, scenarios, sim, weather

log = logging.getLogger("heatshed")
WEATHER_EVERY_S = 30 * 60


async def _weather_loop():
    """Refresh live weather every 30 minutes (and NASA POWER history once if missing).
    Failures are stored and shown in the UI; sample data is never substituted."""
    from app.services import weather as ws
    first = True
    while True:
        try:
            r = await asyncio.to_thread(ws.refresh_live)
            if not r["ok"]:
                log.warning("Open-Meteo refresh failed: %s", r["error"])
            if first and ws.status()["nasa_power"]["last_success"] is None:
                await asyncio.to_thread(ws.refresh_history)
            first = False
        except Exception:  # keep the loop alive
            log.exception("weather refresh crashed")
        await asyncio.sleep(WEATHER_EVERY_S)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_seeded()  # builds the fictional demo estate on first run only
    from app.services.weather import weather_mode
    task = None
    if weather_mode() == "live" and os.getenv("HEATSHED_WEATHER_AUTOREFRESH", "1") != "0":
        task = asyncio.create_task(_weather_loop())
    yield
    if task:
        task.cancel()


settings = get_settings()
app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
for r in (health.router, auth.router, admin.router, buildings.router, sim.router, alerts.router, diagnose.router, geo.router,
          notifications.router, satellite.router, scenarios.router, weather.router, heatfix.router, actions.router, copilot.router, reports.router, iot.router, heatsense.router, ml.router):
    app.include_router(r, prefix="/api")
