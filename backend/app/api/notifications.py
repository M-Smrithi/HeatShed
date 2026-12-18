"""In-app notifications only. HeatShed does not send email, SMS or push messages."""
from fastapi import APIRouter, Depends, HTTPException

from app.db import connect
from app.services.auth import get_current_user, iso, now_utc

router = APIRouter(prefix="/notifications", tags=["notifications"])
NOTE = "In-app only. No email, SMS or push notification is sent."


@router.get("")
def list_notifications(limit: int = 30, user: dict = Depends(get_current_user)):
    with connect() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT ?", (user["id"], min(limit, 200)))]
        unread = con.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND read_at IS NULL", (user["id"],)).fetchone()[0]
    return {"items": rows, "unread": unread, "note": NOTE}


@router.post("/{nid}/read")
def mark_read(nid: int, user: dict = Depends(get_current_user)):
    with connect() as con:
        r = con.execute("UPDATE notifications SET read_at=COALESCE(read_at, ?) WHERE id=? AND user_id=?", (iso(now_utc()), nid, user["id"]))
        if r.rowcount == 0:
            raise HTTPException(404, "Notification not found")
    return {"ok": True}


@router.post("/read-all")
def mark_all(user: dict = Depends(get_current_user)):
    with connect() as con:
        n = con.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", (iso(now_utc()), user["id"])).rowcount
    return {"marked": n}
