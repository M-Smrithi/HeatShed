from fastapi import APIRouter

from app.config import get_settings
from app.db import connect

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    s = get_settings()
    with connect() as con:
        n = con.execute("SELECT COUNT(*) FROM buildings WHERE is_active=1").fetchone()[0]
    return {"status": "ok", "app": s.app_name, "version": s.version, "buildings_loaded": n}
