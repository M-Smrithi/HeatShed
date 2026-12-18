"""PDF and CSV reports, scoped to the requesting user and recorded in the audit log."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.db import connect
from app.services import reports
from app.services.auth import audit, check_building, get_current_user

router = APIRouter(prefix="/reports", tags=["reports"])


def _stamp():
    return datetime.now().strftime("%Y%m%d-%H%M")


@router.get("/estate.pdf")
def estate(user: dict = Depends(get_current_user)):
    pdf = reports.estate_pdf(user)
    with connect() as con:
        audit(con, user, "report_estate_pdf", "report", None, {"bytes": len(pdf)})
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="HeatShed estate report {_stamp()}.pdf"'})


@router.get("/building/{building_id}.pdf")
def building(building_id: str, user: dict = Depends(get_current_user)):
    with connect() as con:
        r = con.execute("SELECT is_active FROM buildings WHERE id=?", (building_id,)).fetchone()
    if r is None:
        raise HTTPException(404, "Building not found")
    check_building(user, building_id)
    pdf = reports.building_pdf(user, building_id)
    with connect() as con:
        audit(con, user, "report_building_pdf", "building", building_id, {"bytes": len(pdf)})
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="HeatShed {building_id} report {_stamp()}.pdf"'})


@router.get("/{kind}.csv")
def export(kind: str, building_id: str | None = Query(None, max_length=12), days: int = Query(7, ge=1, le=60),
           user: dict = Depends(get_current_user)):
    if kind not in reports.CSV_KINDS:
        raise HTTPException(404, "Unknown export")
    try:
        text = reports.csv_export(user, kind, building_id, days)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    with connect() as con:
        audit(con, user, "report_csv", "report", kind, {"building_id": building_id})
    name = f"HeatShed {kind}{' ' + building_id if building_id else ''} {_stamp()}.csv"
    return Response("﻿" + text, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})
