"""IoT API. Devices authenticate with X-Device-Key (no user session). People manage devices with
their normal login: Admins create, rotate and disable; Facility Managers see devices and readings
for their own buildings (and the shared KINFRA site)."""
import re
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.db import connect
from app.services import iot
from app.services.auth import audit, check_building, get_current_user, require_admin

router = APIRouter(prefix="/iot", tags=["IoT sensors"])


class NewDevice(BaseModel):
    id: str = Field(..., min_length=3, max_length=32)
    name: str = Field(..., min_length=2, max_length=80)
    site: Literal["demo", "kinfra"] = "demo"
    building_id: str | None = Field(None, max_length=12)
    location: str | None = Field(None, max_length=120)
    sensors: list[Literal["t_in", "rh_in", "t_globe", "t_roof"]] = Field(["t_in", "rh_in", "t_globe"], min_length=1)
    is_test: bool = False
    expected_interval_s: int = Field(60, ge=10, le=3600)
    notes: str | None = Field(None, max_length=500)

    @field_validator("id")
    @classmethod
    def _id(cls, v):
        if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$", v):
            raise ValueError("Use letters, digits, - and _ (3-32 characters)")
        return v.upper()


class Reading(BaseModel):
    device_id: str = Field(..., max_length=32)
    ts: str | None = Field(None, max_length=40, description="ISO 8601 with time zone; omit to use the server time")
    seq: int | None = None
    t_in: float | None = None
    rh_in: float | None = None
    t_globe: float | None = None
    t_roof: float | None = None
    battery_v: float | None = None
    rssi: float | None = None
    firmware: str | None = Field(None, max_length=40)


def _err(e):
    raise HTTPException(e.status, str(e))


@router.post("/readings")
def ingest(body: Reading, x_device_key: str | None = Header(None)):
    """Device endpoint. Send JSON with header X-Device-Key. Response tells the device the heat level."""
    try:
        return iot.ingest(body.device_id.upper(), x_device_key, body.model_dump(exclude_none=True))
    except iot.IoTError as e:
        _err(e)


@router.post("/readings/batch")
def ingest_batch(body: list[Reading], x_device_key: str | None = Header(None)):
    if len(body) > 500:
        raise HTTPException(413, "At most 500 readings per batch")
    out = []
    for r in body:
        try:
            out.append(iot.ingest(r.device_id.upper(), x_device_key, r.model_dump(exclude_none=True)))
        except iot.IoTError as e:
            if e.status == 401:
                _err(e)
            out.append({"accepted": False, "error": str(e)})
    return {"results": out, "accepted": sum(1 for x in out if x.get("accepted"))}


@router.get("/devices")
def devices(site: str | None = Query(None, pattern="^(demo|kinfra)$"), user: dict = Depends(get_current_user)):
    return iot.list_devices(None if user["role"] == "admin" else user["building_ids"], site)


@router.post("/devices", status_code=201)
def create(body: NewDevice, user: dict = Depends(require_admin)):
    try:
        d = iot.create_device(user, body.model_dump())
    except iot.IoTError as e:
        _err(e)
    with connect() as con:
        audit(con, user, "device_create", "device", d["id"], {"site": d["site"], "building_id": d["building_id"], "is_test": d["is_test"]})
    return d


@router.post("/devices/{did}/rotate-key")
def rotate(did: str, user: dict = Depends(require_admin)):
    try:
        r = iot.rotate_key(did.upper())
    except iot.IoTError as e:
        _err(e)
    with connect() as con:
        audit(con, user, "device_rotate_key", "device", did.upper())
    return r


@router.post("/devices/{did}/{state}")
def activate(did: str, state: Literal["enable", "disable"], user: dict = Depends(require_admin)):
    try:
        d = iot.set_active(did.upper(), state == "enable")
    except iot.IoTError as e:
        _err(e)
    with connect() as con:
        audit(con, user, f"device_{state}", "device", did.upper())
    return d


@router.get("/readings")
def readings(device_id: str | None = None, building_id: str | None = None, site: str | None = Query(None, pattern="^(demo|kinfra)$"),
             hours: int = Query(24, ge=1, le=168), user: dict = Depends(get_current_user)):
    if building_id:
        check_building(user, building_id)
    if device_id:
        devs = {d["id"]: d for d in iot.list_devices(None if user["role"] == "admin" else user["building_ids"])}
        if device_id.upper() not in devs:
            raise HTTPException(403 if user["role"] != "admin" else 404, "Device not available")
    if user["role"] != "admin" and not (building_id or device_id or site == "kinfra"):
        raise HTTPException(422, "Choose a building, device or the KINFRA site")
    rows = iot.readings(device_id.upper() if device_id else None, building_id, site, hours)
    return {"readings": rows, "count": len(rows)}


@router.get("/rejects")
def rejects(device_id: str | None = None, user: dict = Depends(require_admin)):
    return iot.rejects(device_id.upper() if device_id else None)
