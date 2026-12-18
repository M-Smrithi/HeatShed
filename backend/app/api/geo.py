import json

from fastapi import APIRouter, Depends, HTTPException

from app.services.auth import get_current_user

from app.config import BACKEND_DIR

router = APIRouter(prefix="/geo", tags=["HeatScan geography"], dependencies=[Depends(get_current_user)])
KINFRA_FILE = BACKEND_DIR.parent / "data" / "geo" / "kinfra_thumba_campus_provisional.geojson"


@router.get("/kinfra-provisional")
def kinfra_provisional():
    """Provisional KINFRA Thumba campus layer (OpenStreetMap-derived; see docs/data-sources)."""
    if not KINFRA_FILE.exists():
        raise HTTPException(404, "Provisional KINFRA layer not built yet: run scripts/build_kinfra_provisional.py")
    return json.loads(KINFRA_FILE.read_text())
