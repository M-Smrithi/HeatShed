"""Building management for the fictional demo estate: create, edit, archive, restore.

* IDs: Admin may give a custom ID (e.g. "WH-101") or leave it blank for the next B-xx.
  IDs are unique across active AND archived buildings, so history can never be mixed up.
* Editing physical properties re-runs the thermal model from the current simulated time
  onward. Readings before that moment are kept as they were (history is preserved).
* Archive = soft delete: monitoring stops, the active alert is closed with a reason, and
  every reading, alert and audit row is kept. Restore brings it back.
"""
import json
import re

from app.data.demo_estate import BUILDINGS, ROOF_TYPES
from app.db import connect, row_to_building
from app.services import heatalert, simrun

PHYSICAL = {"width_m", "depth_m", "height_m", "roof_type", "ach", "machine_w_m2", "workers", "x", "y"}
ID_RE = re.compile(r"^[A-Z]{1,4}-\d{2,4}$")
PLAN = {"width_m": 300.0, "depth_m": 240.0}   # usable area of the fictional estate plan (local metres)
BUILDING_TYPES = sorted({b[12] for b in BUILDINGS} | {"Paint shop", "Foundry", "Cold storage", "Spinning mill",
                                                       "Fabric dyeing", "Rubber processing", "Workshop", "Other"})


class BuildingError(ValueError):
    def __init__(self, msg, status=422):
        super().__init__(msg)
        self.status = status


def _get(con, bid):
    r = con.execute("SELECT * FROM buildings WHERE id=?", (bid,)).fetchone()
    return row_to_building(r) if r else None


def _rect(x, y, w, d):
    return {"type": "Polygon", "coordinates": [[[x, y], [x + w, y], [x + w, y + d], [x, y + d], [x, y]]]}


def _origin(b):
    ring = b["footprint"]["coordinates"][0]
    return min(p[0] for p in ring), min(p[1] for p in ring)


def _check_place(con, x, y, w, d, ignore=None):
    if x < 0 or y < 0 or x + w > PLAN["width_m"] or y + d > PLAN["depth_m"]:
        raise BuildingError(f"The building must fit inside the estate plan (0-{PLAN['width_m']:.0f} m by 0-{PLAN['depth_m']:.0f} m).")
    for r in con.execute("SELECT * FROM buildings WHERE is_active=1 AND estate_id='demo'"):
        o = row_to_building(r)
        if o["id"] == ignore:
            continue
        ox, oy = _origin(o)
        gap = 2.0   # at least 2 m between sheds
        if x < ox + o["width_m"] + gap and ox < x + w + gap and y < oy + o["depth_m"] + gap and oy < y + d + gap:
            raise BuildingError(f"This position overlaps or touches {o['id']} ({o['name']}). Pick another spot.")


def _set_managers(con, bid, manager_ids):
    if manager_ids is None:
        return
    for uid in manager_ids:
        u = con.execute("SELECT role, is_active FROM users WHERE id=?", (uid,)).fetchone()
        if u is None or u["role"] != "manager":
            raise BuildingError(f"User {uid} is not a Facility Manager.")
    con.execute("DELETE FROM building_assignments WHERE building_id=? AND user_id IN (SELECT id FROM users WHERE role='manager')", (bid,))
    con.executemany("INSERT OR IGNORE INTO building_assignments VALUES (?,?)", [(u, bid) for u in sorted(set(manager_ids))])


def managers_of(con, bid):
    return [dict(r) for r in con.execute(
        "SELECT u.id, u.name, u.email FROM users u JOIN building_assignments a ON a.user_id=u.id "
        "WHERE a.building_id=? AND u.role='manager' ORDER BY u.name", (bid,))]


def detail(con, bid):
    b = _get(con, bid)
    if b is None:
        return None
    rt = ROOF_TYPES[b["roof_type"]]
    b["roof_properties"] = {k: rt[k] for k in ("absorptance", "emissivity", "u_in")}
    b["x"], b["y"] = _origin(b)
    b["managers"] = managers_of(con, bid)
    b["alert_count"] = con.execute("SELECT COUNT(*) FROM alerts WHERE building_id=?", (bid,)).fetchone()[0]
    b["open_alert"] = con.execute("SELECT id, severity FROM alerts WHERE building_id=? AND status='open'", (bid,)).fetchone()
    b["open_alert"] = dict(b["open_alert"]) if b["open_alert"] else None
    b["reading_count"] = con.execute("SELECT COUNT(*) FROM readings WHERE building_id=?", (bid,)).fetchone()[0]
    b["current_level"] = heatalert.current_level(con, bid) if b["is_active"] else None
    return b


def list_buildings(q=None, use_type=None, status=None, risk=None):
    with connect() as con:
        out = []
        for r in con.execute("SELECT id FROM buildings WHERE estate_id='demo' ORDER BY id"):
            b = detail(con, r[0])
            if status == "active" and not b["is_active"] or status == "archived" and b["is_active"]:
                continue
            if use_type and b["use_type"] != use_type:
                continue
            if risk and heatalert.LEVEL_NAMES.get(b["current_level"] or 0) != risk:
                continue
            if q and q.lower() not in f"{b['id']} {b['name']} {b['use_type']}".lower():
                continue
            out.append(b)
        return out


def create_building(v: dict) -> dict:
    with connect() as con:
        bid = (v.get("id") or "").strip().upper()
        if bid:
            if not ID_RE.match(bid):
                raise BuildingError("ID must look like B-17 or WH-101: 1-4 capital letters, a dash, 2-4 digits.")
        else:
            nums = [int(r[0].split("-")[1]) for r in con.execute("SELECT id FROM buildings WHERE id LIKE 'B-%'")
                    if r[0].split("-")[1].isdigit()]
            bid = f"B-{max(nums) + 1:02d}"
        if con.execute("SELECT is_active FROM buildings WHERE id=?", (bid,)).fetchone():
            raise BuildingError(f"Building ID {bid} is already used (including archived buildings). Choose another.", 409)
        x, y, w, d = v["x"], v["y"], v["width_m"], v["depth_m"]
        _check_place(con, x, y, w, d)
        rt = ROOF_TYPES[v["roof_type"]]
        con.execute(
            "INSERT INTO buildings (id, estate_id, name, use_type, footprint, centroid_x, centroid_y, floor_area_m2, width_m, depth_m, "
            "height_m, roof_type, roof_label, has_insulation, ach, machine_w_m2, workers, workload_class, acclimatised, provenance, is_active) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
            (bid, "demo", (v.get("name") or "").strip() or f"Shed {bid}", v["use_type"], json.dumps(_rect(x, y, w, d)),
             x + w / 2, y + d / 2, float(w * d), w, d, v["height_m"], v["roof_type"], rt["label"],
             int(v["roof_type"] == "metal_insulated"), v["ach"], v["machine_w_m2"], v["workers"], v["workload_class"], 1,
             "synthetic (added by Admin to the fictional demo estate)"))
        _set_managers(con, bid, v.get("manager_ids"))
        # A new building has no past: simulate its full series so charts work, but alerts are only
        # evaluated from the current simulated time onward.
        simrun.resimulate(con, [bid], None)
        cur = simrun.cursor(con)
        con.execute("INSERT OR IGNORE INTO alert_state (building_id) VALUES (?)", (bid,))
        _prime_state(con, bid, cur)
        return detail(con, bid)


def _prime_state(con, bid, cur):
    """Start the alert state from the current reading so a new/restored building does not
    replay its whole past as fresh alerts."""
    cfg = heatalert.get_config(con)
    b = con.execute("SELECT id, workload_class FROM buildings WHERE id=?", (bid,)).fetchone()
    rows = [dict(r) for r in con.execute("SELECT * FROM readings WHERE building_id=? AND ts<=? ORDER BY ts DESC LIMIT 2",
                                         (bid, cur))][::-1]
    heatalert._process_building(con, dict(b), cfg[b["workload_class"]], rows, heatalert.get_settings(con), notify=False)


def update_building(bid: str, values: dict) -> dict | None:
    with connect() as con:
        b = _get(con, bid)
        if b is None:
            return None
        if not b["is_active"]:
            raise BuildingError("Archived buildings cannot be edited. Restore it first.", 409)
        managers = values.pop("manager_ids", None)
        x0, y0 = _origin(b)
        x, y = values.pop("x", x0), values.pop("y", y0)
        w, d = values.get("width_m", b["width_m"]), values.get("depth_m", b["depth_m"])
        moved = (x, y, w, d) != (x0, y0, b["width_m"], b["depth_m"])
        if moved:
            _check_place(con, x, y, w, d, ignore=bid)
            values.update(footprint=json.dumps(_rect(x, y, w, d)), centroid_x=x + w / 2, centroid_y=y + d / 2, floor_area_m2=float(w * d))
        if "roof_type" in values:
            values["roof_label"] = ROOF_TYPES[values["roof_type"]]["label"]
            values["has_insulation"] = int(values["roof_type"] == "metal_insulated")
        changed = {k: v for k, v in values.items() if b.get(k) != v}
        if changed:
            con.execute(f"UPDATE buildings SET {', '.join(f'{k}=?' for k in changed)} WHERE id=?", (*changed.values(), bid))
        _set_managers(con, bid, managers)
        recalculated = bool((PHYSICAL | {"footprint"}) & changed.keys())
        if recalculated:
            simrun.resimulate(con, [bid], simrun.cursor(con))
        out = detail(con, bid)
        out["recalculated_from"] = simrun.cursor(con) if recalculated else None
        out["changed"] = sorted(k for k in changed if k not in ("roof_label", "has_insulation", "centroid_x", "centroid_y"))
        return out


def archive(bid: str, user: dict, reason: str) -> dict | None:
    from app.services.auth import iso, now_utc
    with connect() as con:
        b = _get(con, bid)
        if b is None:
            return None
        if not b["is_active"]:
            raise BuildingError("Already archived.", 409)
        con.execute("UPDATE buildings SET is_active=0, archived_at=?, archived_by=? WHERE id=?", (iso(now_utc()), user["email"], bid))
        heatalert.close_for_archived_building(con, bid, user, simrun.cursor(con))
        return detail(con, bid)


def restore(bid: str) -> dict | None:
    with connect() as con:
        b = _get(con, bid)
        if b is None:
            return None
        if b["is_active"]:
            raise BuildingError("This building is not archived.", 409)
        con.execute("UPDATE buildings SET is_active=1, archived_at=NULL, archived_by=NULL WHERE id=?", (bid,))
        cur = simrun.cursor(con)
        simrun.resimulate(con, [bid], cur)   # catch up with any scenario that ran while archived
        con.execute("DELETE FROM alert_state WHERE building_id=?", (bid,))
        _prime_state(con, bid, cur)
        return detail(con, bid)


def clear_retrofits(bid: str) -> dict | None:
    """Demo helper (Admin): remove measures recorded as installed by HeatAction and rebuild the
    building's whole simulated series without them. Work orders keep their history."""
    with connect() as con:
        b = _get(con, bid)
        if b is None:
            return None
        if not b["retrofits"]:
            raise BuildingError("No installed measures to remove.", 409)
        con.execute("UPDATE buildings SET retrofits='[]' WHERE id=?", (bid,))
        simrun.resimulate(con, [bid], None)
        out = detail(con, bid)
        out["removed"] = b["retrofits"]
        return out
