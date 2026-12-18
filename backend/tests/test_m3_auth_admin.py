"""Milestone 3: authentication, roles, admin operations and audit trail."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.migrations import latest_version
from app.services import auth


def _fresh_client():
    return TestClient(app)


# ---------- passwords & sessions ----------
def test_password_hashing_roundtrip():
    h = auth.hash_password("correct horse battery")
    assert h.startswith("scrypt$") and "correct horse" not in h
    assert auth.verify_password("correct horse battery", h)
    assert not auth.verify_password("wrong", h)
    assert auth.hash_password("same") != auth.hash_password("same")  # random salt


def test_unauthenticated_requests_are_rejected(anon):
    assert anon.get("/api/health").status_code == 200  # public
    assert anon.get("/api/auth/config").status_code == 200  # public
    for path in ("/api/buildings", "/api/alerts", "/api/sim/state", "/api/buildings/B-12/diagnosis", "/api/admin/users"):
        assert anon.get(path).status_code == 401, path


def test_login_failure_is_generic_and_audited(anon, client):
    r = anon.post("/api/auth/login", json={"email": "admin@heatshed.demo", "password": "nope"})
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect email or password."
    r2 = anon.post("/api/auth/login", json={"email": "nobody@x.io", "password": "nope"})
    assert r2.json()["detail"] == r.json()["detail"]  # same message: does not reveal which emails exist
    log = client.get("/api/admin/audit", params={"action": "login_failed"}).json()["entries"]
    assert log and "nope" not in str(log)  # passwords are never logged


def test_me_and_logout_revokes_session(anon):
    c = _fresh_client()
    tok = c.post("/api/auth/login", json={"email": "admin@heatshed.demo", "password": "test-admin-password"}).json()["token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    me = c.get("/api/auth/me").json()
    assert me["role"] == "admin" and "manage_users" in me["permissions"] and "password_hash" not in me
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/auth/me").status_code == 401


def test_expired_session(anon):
    c = _fresh_client()
    tok = c.post("/api/auth/login", json={"email": "manager@heatshed.demo", "password": "test-manager-password"}).json()["token"]
    with connect() as con:
        con.execute("UPDATE sessions SET expires_at=? WHERE token_hash=?",
                    ((datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(), auth._token_hash(tok)))
    r = c.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401 and "expired" in r.json()["detail"]


def test_demo_login_buttons(anon, monkeypatch):
    assert anon.get("/api/auth/config").json()["demo_mode"] is True
    r = anon.post("/api/auth/demo-login", json={"role": "manager"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "manager"
    monkeypatch.setenv("HEATSHED_DEMO_MODE", "0")
    assert anon.post("/api/auth/demo-login", json={"role": "admin"}).status_code == 403
    assert anon.get("/api/auth/config").json()["demo_accounts"] == []


def test_forgot_password_is_an_honest_placeholder(anon):
    assert "not set up" in anon.post("/api/auth/forgot-password").json()["message"]


# ---------- facility manager permissions ----------
def test_manager_sees_only_assigned_buildings(manager):
    ids = [b["id"] for b in manager.get("/api/buildings").json()]
    assert ids == ["B-06", "B-08", "B-12", "B-13", "B-14", "B-16"]
    assert manager.get("/api/buildings/B-12/readings").status_code == 200
    for path in ("/api/buildings/B-01", "/api/buildings/B-01/readings", "/api/buildings/B-01/diagnosis"):
        assert manager.get(path).status_code == 403, path


def test_manager_cannot_use_admin_functions(manager):
    assert manager.post("/api/sim/advance", json={"hours": 1}).status_code == 403
    assert manager.post("/api/sim/reset").status_code == 403
    assert manager.put("/api/alert-config/moderate", json={"reference_wbgt": 30}).status_code == 403
    for path in ("/api/admin/users", "/api/admin/audit", "/api/admin/system", "/api/admin/buildings"):
        assert manager.get(path).status_code == 403, path


def test_manager_alerts_are_scoped_and_acknowledgeable(fresh, manager):
    fresh.post("/api/sim/advance", json={"hours": 8})
    mine = manager.get("/api/alerts", params={"status": "open"}).json()
    assert mine and all(a["building_id"] in {"B-06", "B-08", "B-12", "B-13", "B-14", "B-16"} for a in mine)
    other = next(a for a in fresh.get("/api/alerts", params={"status": "open"}).json() if a["building_id"] == "B-02")
    assert manager.post(f"/api/alerts/{other['id']}/acknowledge", json={}).status_code == 403
    r = manager.post(f"/api/alerts/{mine[0]['id']}/acknowledge", json={})
    assert r.status_code == 200 and r.json()["acknowledged_by"] == "Demo Facility Manager"


# ---------- admin: users ----------
def test_admin_user_lifecycle(client):
    assert client.post("/api/admin/users", json={"email": "bad", "name": "X Y", "role": "manager", "password": "longenough1"}).status_code == 422
    assert client.post("/api/admin/users", json={"email": "a@b.co", "name": "X Y", "role": "manager", "password": "short"}).status_code == 422
    r = client.post("/api/admin/users", json={"email": "priya@estate.example", "name": "Priya Nair", "role": "manager",
                                               "password": "a-long-password", "building_ids": ["B-01"]})
    assert r.status_code == 201
    uid = r.json()["id"]
    assert r.json()["building_ids"] == ["B-01"]
    assert client.post("/api/admin/users", json={"email": "PRIYA@estate.example", "name": "Dup", "role": "manager",
                                                  "password": "a-long-password"}).status_code == 409
    c = _fresh_client()
    tok = c.post("/api/auth/login", json={"email": "priya@estate.example", "password": "a-long-password"}).json()["token"]
    # deactivate: existing session stops working and new logins are blocked
    assert client.patch(f"/api/admin/users/{uid}", json={"is_active": False}).json()["is_active"] is False
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "priya@estate.example", "password": "a-long-password"})
    assert r.status_code == 403 and "deactivated" in r.json()["detail"]
    # assignments and role change
    assert client.put(f"/api/admin/users/{uid}/buildings", json={"building_ids": ["B-02", "B-03"]}).json()["building_ids"] == ["B-02", "B-03"]
    assert client.put(f"/api/admin/users/{uid}/buildings", json={"building_ids": ["ZZZ"]}).status_code == 422
    assert client.patch(f"/api/admin/users/{uid}", json={"role": "admin", "is_active": True}).json()["role"] == "admin"
    actions = {e["action"] for e in client.get("/api/admin/audit").json()["entries"]}
    assert {"user_create", "user_deactivate", "user_assignments", "login_blocked_inactive"} <= actions


def test_admin_cannot_lock_themselves_out(client):
    me = client.get("/api/auth/me").json()
    assert client.patch(f"/api/admin/users/{me['id']}", json={"is_active": False}).status_code == 409
    assert client.patch(f"/api/admin/users/{me['id']}", json={"role": "manager"}).status_code == 409


# ---------- admin: buildings ----------
def _peak(client, bid):
    rs = client.get(f"/api/buildings/{bid}/readings", params={"scope": "all"}).json()["readings"]
    return max(r["t_in"] for r in rs)


def _peak_after(client, bid, ts):
    rs = client.get(f"/api/buildings/{bid}/readings", params={"scope": "all"}).json()["readings"]
    return max(r["t_in"] for r in rs if r["ts"] > ts), [r for r in rs if r["ts"] <= ts]


def test_editing_roof_reruns_the_thermal_model_from_now_on(fresh):
    # Milestone 4: edits re-run the model from the current simulated time; earlier history is kept.
    cur = fresh.get("/api/sim/state").json()["cursor_ts"]
    before, hist = _peak_after(fresh, "B-13", cur)
    b = fresh.patch("/api/admin/buildings/B-13", json={"roof_type": "metal_cool_coated"}).json()
    assert b["roof_label"].startswith("Metal sheet, white") and b["recalculated_from"] == cur
    after, hist2 = _peak_after(fresh, "B-13", cur)
    assert after < before - 2 and hist2 == hist
    fresh.patch("/api/admin/buildings/B-13", json={"roof_type": "metal_bare"})
    assert _peak_after(fresh, "B-13", cur)[0] == pytest.approx(before, abs=0.05)


def test_building_validation_archive_and_create(client):
    assert client.patch("/api/admin/buildings/B-01", json={"ach": 999}).status_code == 422
    assert client.patch("/api/admin/buildings/B-01", json={"roof_type": "gold"}).status_code == 422
    assert client.post("/api/admin/buildings/B-15/archive", json={"reason": "test archive"}).status_code == 200
    assert "B-15" not in [b["id"] for b in client.get("/api/buildings").json()]
    assert client.post("/api/admin/buildings/B-15/restore").status_code == 200
    nb = client.post("/api/admin/buildings", json={"use_type": "Paint shop", "x": 245, "y": 10, "width_m": 30, "depth_m": 20}).json()
    assert nb["id"] == "B-17" and nb["provenance"].startswith("synthetic")
    assert len(client.get("/api/buildings/B-17/readings", params={"scope": "all"}).json()["readings"]) == 720
    client.post("/api/admin/buildings/B-17/archive", json={"reason": "test cleanup"})


def test_system_status_and_migrations(client):
    s = client.get("/api/admin/system").json()
    assert s["backend"] == "ok" and s["database"]["integrity"] == "ok"
    assert s["database"]["schema_version"] == latest_version()
