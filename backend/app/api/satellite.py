"""HeatScan satellite layer: Landsat surface temperature (~100 m). Context only, never alerts."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse

from app.services import satellite
from app.services.auth import audit, get_current_user, require_admin
from app.db import connect

router = APIRouter(prefix="/satellite", tags=["HeatScan satellite"])


@router.get("/observations")
def observations(user: dict = Depends(get_current_user)):
    return satellite.list_observations()


@router.get("/observations/{obs_id}")
def observation(obs_id: int, user: dict = Depends(get_current_user)):
    o = satellite.get(obs_id)
    if o is None:
        raise HTTPException(404, "Observation not found")
    return o


@router.get("/observations/{obs_id}/image.png")
def image(obs_id: int, user: dict = Depends(get_current_user)):
    p = satellite.image_path(obs_id)
    if p is None or not p.exists():
        raise HTTPException(404, "Image not found")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/observations/{obs_id}/pixel")
def pixel(obs_id: int, lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180),
          user: dict = Depends(get_current_user)):
    r = satellite.pixel(obs_id, lat, lon)
    if r is None:
        raise HTTPException(404, "Observation not found")
    return r


@router.post("/ingest")
def ingest(user: dict = Depends(require_admin)):
    """Admin: scan data/raw/landsat for new GeoTIFFs (already-ingested files are skipped by hash)."""
    res = satellite.ingest_folder()
    with connect() as con:
        audit(con, user, "satellite_ingest", "satellite", None, {"files": len(res)})
    return res
