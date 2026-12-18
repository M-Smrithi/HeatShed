"""Admin workspace API. Every route requires the Admin role (checked on the server)."""
import json
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.config import get_settings
from app.data.demo_estate import ROOF_TYPES
from app.db import connect, row_to_building
from app.migrations import current_version, latest_version
from app.services import estate
from app.services.auth import audit, hash_password, iso, now_utc, public_user, require_admin

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])
STARTED = time.time()
RoofType = Literal[tuple(ROOF_TYPES.keys())]  # type: ignore[valid-type]


class NewUser(BaseModel):
    email: str = Field(..., max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(..., min_length=2, max_length=80)
    role: Literal["admin", "manager"]
    password: str = Field(..., min_length=10, max_length=200, description="At least 10 characters")
    building_ids: list[str] = []


class UserPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=80)
    role: Literal["admin", "manager"] | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    password: str = Field(..., min_length=10, max_length=200)


class Assignments(BaseModel):
    building_ids: list[str]


class BuildingPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=80)
    use_type: str | None = Field(None, min_length=2, max_length=80)
    x: float | None = Field(None, ge=0, le=300)
    y: float | None = Field(None, ge=0, le=240)
    width_m: float | None = Field(None, ge=10, le=80)
    depth_m: float | None = Field(None, ge=10, le=60)
    roof_type: RoofType | None = None
    height_m: float | None = Field(None, ge=3, le=20)
    ach: float | None = Field(None, ge=0.5, le=30)
    machine_w_m2: float | None = Field(None, ge=0, le=150)
    workers: int | None = Field(None, ge=0, le=500)
    workload_class: Literal["light", "moderate", "heavy"] | None = None
    manager_ids: list[int] | None = None


class NewBuilding(BaseModel):
    id: str | None = Field(None, max_length=9, description="Optional custom ID such as WH-101; blank = next B-xx")
    name: str | None = Field(None, max_length=80)
    use_type: str = Field(..., min_length=2, max_length=80)
    x: float = Field(..., ge=0, le=300)
    y: float = Field(..., ge=0, le=240)
    width_m: float = Field(..., ge=10, le=80)
    depth_m: float = Field(..., ge=10, le=60)
    height_m: float = Field(7, ge=3, le=20)
    roof_type: RoofType = "metal_bare"
    ach: float = Field(6, ge=0.5, le=30)
    machine_w_m2: float = Field(10, ge=0, le=150)
    workers: int = Field(20, ge=0, le=500)
    workload_class: Literal["light", "moderate", "heavy"] = "moderate"
    manager_ids: list[int] = []

    @field_validator("use_type")
    @classmethod
    def strip(cls, v):
        return v.strip()


class ArchiveBody(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


def _user(con, uid):
    u = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if u is None:
        raise HTTPException(404, "User not found")
    return u


def _active_admins(con):
    return con.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]


# ---------------- users ----------------
@router.get("/users")
def users():
    with connect() as con:
        return [public_user(u, con) for u in con.execute("SELECT * FROM users ORDER BY role, email")]


@router.post("/users", status_code=201)
def create_user(body: NewUser, admin: dict = Depends(require_admin)):
    with connect() as con:
        if con.execute("SELECT 1 FROM users WHERE email=?", (body.email,)).fetchone():
            raise HTTPException(409, "A user with this email already exists.")
        cur = con.execute("INSERT INTO users (email, name, role, password_hash, is_active, is_demo, created_at) VALUES (?,?,?,?,1,0,?)",
                          (body.email, body.name.strip(), body.role, hash_password(body.password), iso(now_utc())))
        uid = cur.lastrowid
        for b in body.building_ids:
            if con.execute("SELECT 1 FROM buildings WHERE id=?", (b,)).fetchone():
                con.execute("INSERT OR IGNORE INTO building_assignments VALUES (?,?)", (uid, b))
        audit(con, admin, "user_create", "user", uid, {"email": body.email, "role": body.role})
        return public_user(_user(con, uid), con)


@router.patch("/users/{uid}")
def update_user(uid: int, body: UserPatch, admin: dict = Depends(require_admin)):
    values = body.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(422, "Nothing to change")
    with connect() as con:
        u = _user(con, uid)
        losing_admin = u["role"] == "admin" and u["is_active"] and (values.get("role") == "manager" or values.get("is_active") is False)
        if uid == admin["id"] and (values.get("is_active") is False or values.get("role") == "manager"):
            raise HTTPException(409, "You cannot deactivate or demote your own account.")
        if losing_admin and _active_admins(con) <= 1:
            raise HTTPException(409, "There must always be at least one active Admin.")
        if "is_active" in values:
            values["is_active"] = int(values["is_active"])
        con.execute(f"UPDATE users SET {', '.join(f'{k}=?' for k in values)} WHERE id=?", (*values.values(), uid))
        if values.get("is_active") == 0:
            con.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (uid,))
        action = "user_deactivate" if values.get("is_active") == 0 else "user_reactivate" if values.get("is_active") == 1 else \
            "user_role_change" if "role" in values else "user_update"
        audit(con, admin, action, "user", uid, {"email": u["email"], **{k: v for k, v in values.items()}})
        return public_user(_user(con, uid), con)


@router.post("/users/{uid}/password")
def reset_password(uid: int, body: PasswordReset, admin: dict = Depends(require_admin)):
    with connect() as con:
        u = _user(con, uid)
        con.execute("UPDATE users SET password_hash=? WHERE id=?", (hash_password(body.password), uid))
        con.execute("UPDATE sessions SET revoked=1 WHERE user_id=?", (uid,))
        audit(con, admin, "user_password_reset", "user", uid, {"email": u["email"]})
        return {"ok": True}


@router.put("/users/{uid}/buildings")
def set_assignments(uid: int, body: Assignments, admin: dict = Depends(require_admin)):
    with connect() as con:
        u = _user(con, uid)
        known = {r[0] for r in con.execute("SELECT id FROM buildings")}
        bad = [b for b in body.building_ids if b not in known]
        if bad:
            raise HTTPException(422, f"Unknown buildings: {', '.join(bad)}")
        con.execute("DELETE FROM building_assignments WHERE user_id=?", (uid,))
        con.executemany("INSERT INTO building_assignments VALUES (?,?)", [(uid, b) for b in sorted(set(body.building_ids))])
        audit(con, admin, "user_assignments", "user", uid, {"email": u["email"], "building_ids": sorted(set(body.building_ids))})
        return public_user(u, con)


# ---------------- buildings ----------------
def _berr(e: estate.BuildingError):
    raise HTTPException(e.status, str(e))


@router.get("/buildings")
def buildings(q: str | None = Query(None, max_length=60), use_type: str | None = None,
              status: Literal["active", "archived", "all"] = "all", risk: Literal["green", "yellow", "orange", "red"] | None = None):
    return estate.list_buildings(q, use_type, None if status == "all" else status, risk)


@router.get("/buildings/{bid}")
def building_detail(bid: str):
    with connect() as con:
        b = estate.detail(con, bid)
    if b is None:
        raise HTTPException(404, "Building not found")
    return b


@router.get("/building-options")
def building_options():
    """Everything the Add/Edit form needs."""
    with connect() as con:
        managers = [dict(r) for r in con.execute("SELECT id, name, email FROM users WHERE role='manager' AND is_active=1 ORDER BY name")]
    return {"roof_types": [{"id": k, "label": v["label"], **{p: v[p] for p in ("absorptance", "emissivity", "u_in")}}
                           for k, v in ROOF_TYPES.items()],
            "building_types": estate.BUILDING_TYPES, "managers": managers, "plan": estate.PLAN,
            "id_pattern": estate.ID_RE.pattern}


@router.get("/roof-types")
def roof_types():
    return [{"id": k, "label": v["label"]} for k, v in ROOF_TYPES.items()]


@router.patch("/buildings/{bid}")
def update_building(bid: str, body: BuildingPatch, admin: dict = Depends(require_admin)):
    values = body.model_dump(exclude_none=True)
    if not values:
        raise HTTPException(422, "Nothing to change")
    try:
        b = estate.update_building(bid, dict(values))
    except estate.BuildingError as e:
        _berr(e)
    if b is None:
        raise HTTPException(404, "Building not found")
    with connect() as con:
        audit(con, admin, "building_update", "building", bid, {"changed": b["changed"], **values,
                                                                  "recalculated_from": b["recalculated_from"]})
    return b


@router.post("/buildings", status_code=201)
def create_building(body: NewBuilding, admin: dict = Depends(require_admin)):
    try:
        b = estate.create_building(body.model_dump())
    except estate.BuildingError as e:
        _berr(e)
    with connect() as con:
        audit(con, admin, "building_create", "building", b["id"],
              {"use_type": b["use_type"], "roof_type": b["roof_type"], "managers": [m["email"] for m in b["managers"]]})
    return b


@router.post("/buildings/{bid}/archive")
def archive_building(bid: str, body: ArchiveBody, admin: dict = Depends(require_admin)):
    try:
        b = estate.archive(bid, admin, body.reason)
    except estate.BuildingError as e:
        _berr(e)
    if b is None:
        raise HTTPException(404, "Building not found")
    with connect() as con:
        audit(con, admin, "building_archive", "building", bid, {"reason": body.reason})
    return b


@router.post("/buildings/{bid}/clear-retrofits")
def clear_retrofits(bid: str, admin: dict = Depends(require_admin)):
    try:
        b = estate.clear_retrofits(bid)
    except estate.BuildingError as e:
        _berr(e)
    if b is None:
        raise HTTPException(404, "Building not found")
    with connect() as con:
        audit(con, admin, "building_clear_retrofits", "building", bid, {"removed": b["removed"]})
    return b


@router.post("/buildings/{bid}/restore")
def restore_building(bid: str, admin: dict = Depends(require_admin)):
    try:
        b = estate.restore(bid)
    except estate.BuildingError as e:
        _berr(e)
    if b is None:
        raise HTTPException(404, "Building not found")
    with connect() as con:
        audit(con, admin, "building_restore", "building", bid)
    return b


# ---------------- audit & system ----------------
@router.get("/audit")
def audit_log(limit: int = Query(200, ge=1, le=1000), action: str | None = None, q: str | None = Query(None, max_length=80)):
    sql, args = "SELECT * FROM audit_log WHERE 1=1", []
    if action:
        sql += " AND action=?"
        args.append(action)
    if q:
        sql += " AND (user_email LIKE ? OR object_id LIKE ? OR detail LIKE ?)"
        args += [f"%{q}%"] * 3
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    with connect() as con:
        rows = [dict(r) for r in con.execute(sql, args)]
        actions = [r[0] for r in con.execute("SELECT DISTINCT action FROM audit_log ORDER BY action")]
    for r in rows:
        r["detail"] = json.loads(r["detail"])
    return {"entries": rows, "actions": actions}


@router.get("/system")
def system():
    s = get_settings()
    with connect() as con:
        counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("users", "buildings", "readings", "alerts", "audit_log", "sessions", "notifications", "satellite_observations", "scenario_runs", "weather_observations")}
        users_active = con.execute("SELECT COUNT(*) FROM users WHERE is_active=1").fetchone()[0]
        open_alerts = con.execute("SELECT COUNT(*) FROM alerts WHERE status='open'").fetchone()[0]
        version = current_version(con)
        sim = dict(con.execute("SELECT * FROM sim_state WHERE id=1").fetchone())
        integrity = con.execute("PRAGMA quick_check").fetchone()[0]
    return {"backend": "ok", "uptime_s": round(time.time() - STARTED), "app_version": s.app_version if hasattr(s, "app_version") else s.version,
            "database": {"path": s.db_path.name, "size_kb": round(s.db_path.stat().st_size / 1024), "schema_version": version,
                         "latest_schema_version": latest_version(), "integrity": integrity},
            "counts": counts, "users_active": users_active, "open_alerts": open_alerts, "simulation": sim}
