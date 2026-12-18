from fastapi import APIRouter, Depends, HTTPException, Query

from app.db import connect, row_to_building
from app.services import heatalert
from app.services.auth import check_building, get_current_user

router = APIRouter(tags=["estate & HeatSense"])


def _cursor(con):
    return con.execute("SELECT cursor_ts FROM sim_state WHERE id=1").fetchone()[0]


def _latest(con, bid, cursor):
    r = con.execute("SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT 1", (bid, cursor)).fetchone()
    return dict(r) if r else None


@router.get("/estates")
def estates(user: dict = Depends(get_current_user)):
    with connect() as con:
        return [dict(r) for r in con.execute("SELECT * FROM estates")]


@router.get("/buildings")
def list_buildings(estate_id: str = "demo", user: dict = Depends(get_current_user)):
    """Active buildings with their current state. Facility Managers see only their assigned buildings."""
    with connect() as con:
        cursor = _cursor(con)
        cfg = heatalert.get_config(con)
        day = cursor[:10]
        out = []
        for r in con.execute("SELECT * FROM buildings WHERE estate_id=? AND is_active=1 ORDER BY id", (estate_id,)):
            b = row_to_building(r)
            if user["role"] != "admin" and b["id"] not in user["building_ids"]:
                continue
            lvl = heatalert.current_level(con, b["id"])
            peak = con.execute("SELECT MAX(wbgt_est), MAX(t_in) FROM readings WHERE building_id=? AND ts<=? AND ts>=?",
                               (b["id"], cursor, day + "T00:00")).fetchone()
            b["current"] = {"ts": cursor, "reading": _latest(con, b["id"], cursor),
                            "level": lvl, "level_name": heatalert.LEVEL_NAMES[lvl],
                            "thresholds": heatalert.thresholds(cfg[b["workload_class"]]),
                            "today_peak_wbgt_est": peak[0], "today_peak_t_in": peak[1]}
            out.append(b)
        return out


@router.get("/buildings/{building_id}")
def get_building(building_id: str, user: dict = Depends(get_current_user)):
    with connect() as con:
        r = con.execute("SELECT * FROM buildings WHERE id=?", (building_id,)).fetchone()
        if r is None:
            raise HTTPException(404, f"Building {building_id} not found")
        check_building(user, building_id)
        b = row_to_building(r)
        cursor = _cursor(con)
        lvl = heatalert.current_level(con, building_id)
        cfg = heatalert.get_config(con)[b["workload_class"]]
        b["current"] = {"ts": cursor, "reading": _latest(con, building_id, cursor), "level": lvl,
                        "level_name": heatalert.LEVEL_NAMES[lvl], "thresholds": heatalert.thresholds(cfg)}
        return b


@router.get("/buildings/{building_id}/readings")
def readings(building_id: str, hours: int = Query(48, ge=1, le=720),
             scope: str = Query("upto_cursor", pattern="^(upto_cursor|all)$"), user: dict = Depends(get_current_user)):
    """Hourly HeatSense readings. scope=upto_cursor (default) acts like live data up to the
    simulation clock; scope=all returns the full 30-day simulated record."""
    with connect() as con:
        if con.execute("SELECT 1 FROM buildings WHERE id=?", (building_id,)).fetchone() is None:
            raise HTTPException(404, f"Building {building_id} not found")
        check_building(user, building_id)
        cursor = _cursor(con)
        if scope == "all":
            rows = con.execute("SELECT * FROM readings WHERE building_id=? ORDER BY ts", (building_id,)).fetchall()
        else:
            rows = con.execute("SELECT * FROM (SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT ?) ORDER BY ts",
                               (building_id, cursor, hours)).fetchall()
        return {"building_id": building_id, "cursor_ts": cursor, "scope": scope,
                "data_status": "simulated", "readings": [dict(r) for r in rows]}


@router.get("/weather")
def weather(estate_id: str = "demo", hours: int = Query(48, ge=1, le=720), user: dict = Depends(get_current_user)):
    with connect() as con:
        cursor = _cursor(con)
        rows = con.execute("SELECT * FROM (SELECT * FROM weather WHERE estate_id=? AND ts<=? ORDER BY ts DESC LIMIT ?) ORDER BY ts",
                           (estate_id, cursor, hours)).fetchall()
        return {"estate_id": estate_id, "cursor_ts": cursor, "data_status": "synthetic", "weather": [dict(r) for r in rows]}
