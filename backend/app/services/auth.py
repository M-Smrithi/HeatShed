"""Authentication: password hashing, sessions, current-user and role checks.

* Passwords: scrypt (Python standard library), random 16-byte salt, constant-time compare.
* Sessions: random 32-byte bearer token; only its SHA-256 hash is stored. Tokens expire
  after HEATSHED_SESSION_HOURS (default 8) and are revoked on logout.
* Roles are enforced here (FastAPI dependencies), not only in the browser.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, status

from app.config import BACKEND_DIR
from app.db import connect

N, R, P = 2 ** 14, 8, 1
CREDENTIALS_FILE = BACKEND_DIR / "demo_credentials.txt"   # git-ignored, local only

DEMO_ACCOUNTS = [
    {"email": "admin@heatshed.demo", "name": "Demo Admin", "role": "admin", "env": "HEATSHED_DEMO_ADMIN_PASSWORD", "buildings": []},
    {"email": "manager@heatshed.demo", "name": "Demo Facility Manager", "role": "manager", "env": "HEATSHED_DEMO_MANAGER_PASSWORD",
     "buildings": ["B-06", "B-08", "B-12", "B-13", "B-14", "B-16"]},
]

PERMISSIONS = {
    "admin": ["view_all_buildings", "manage_buildings", "manage_users", "configure_alerts", "control_simulation",
              "manage_all_alerts", "view_audit", "view_system", "generate_reports", "use_copilot", "manage_action_plans"],
    "manager": ["view_assigned_buildings", "acknowledge_assigned_alerts", "generate_reports", "use_copilot", "manage_action_plans"],
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def session_hours() -> float:
    return float(os.getenv("HEATSHED_SESSION_HOURS", "8"))


def demo_mode() -> bool:
    return os.getenv("HEATSHED_DEMO_MODE", "1").strip().lower() not in ("0", "false", "no", "off")


# ---------- passwords ----------
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------- audit ----------
def audit(con, user, action, object_type=None, object_id=None, detail=None):
    sim = con.execute("SELECT cursor_ts FROM sim_state WHERE id=1").fetchone()
    con.execute("INSERT INTO audit_log (ts, sim_ts, user_id, user_email, action, object_type, object_id, detail) VALUES (?,?,?,?,?,?,?,?)",
                (iso(now_utc()), sim[0] if sim else None, user["id"] if user else None, user["email"] if user else None,
                 action, object_type, None if object_id is None else str(object_id), json.dumps(detail or {})))


# ---------- users & sessions ----------
def public_user(u, con=None) -> dict:
    d = {k: u[k] for k in ("id", "email", "name", "role", "is_active", "is_demo", "created_at", "last_login_at")}
    d["is_active"] = bool(d["is_active"])
    d["is_demo"] = bool(d["is_demo"])
    d["permissions"] = PERMISSIONS[u["role"]]
    if con is not None:
        d["building_ids"] = [r[0] for r in con.execute("SELECT building_id FROM building_assignments WHERE user_id=? ORDER BY building_id", (u["id"],))]
    return d


def create_session(con, user_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    exp = now_utc() + timedelta(hours=session_hours())
    con.execute("INSERT INTO sessions VALUES (?,?,?,?,0)", (_token_hash(token), user_id, iso(now_utc()), iso(exp)))
    con.execute("UPDATE users SET last_login_at=? WHERE id=?", (iso(now_utc()), user_id))
    return token, iso(exp)


def login(email: str, password: str):
    failure = None
    with connect() as con:  # audit rows for failures are committed before the error is raised
        u = con.execute("SELECT * FROM users WHERE email=?", (email.strip(),)).fetchone()
        if u is None or not verify_password(password, u["password_hash"]):
            audit(con, None, "login_failed", "user", None, {"email": email.strip()[:120]})
            failure = HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password.")
        elif not u["is_active"]:
            audit(con, dict(u), "login_blocked_inactive", "user", u["id"])
            failure = HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated. Contact an Admin.")
    if failure:
        raise failure
    with connect() as con:
        token, exp = create_session(con, u["id"])
        audit(con, dict(u), "login", "user", u["id"])
        return {"token": token, "expires_at": exp, "user": public_user(u, con)}


def demo_login(role: str):
    if not demo_mode():
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Demo sign-in is turned off on this server.")
    acct = next((a for a in DEMO_ACCOUNTS if a["role"] == role), None)
    if acct is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No demo account for that role.")
    with connect() as con:
        u = con.execute("SELECT * FROM users WHERE email=? AND is_demo=1", (acct["email"],)).fetchone()
        if u is None or not u["is_active"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "The demo account is not available.")
        token, exp = create_session(con, u["id"])
        audit(con, dict(u), "login", "user", u["id"], {"method": "demo button"})
        return {"token": token, "expires_at": exp, "user": public_user(u, con)}


def logout(token: str, user):
    with connect() as con:
        con.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (_token_hash(token),))
        audit(con, user, "logout", "user", user["id"])


def _bearer(request: Request) -> str | None:
    h = request.headers.get("Authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else None


def get_current_user(request: Request) -> dict:
    token = _bearer(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.", headers={"WWW-Authenticate": "Bearer"})
    with connect() as con:
        s = con.execute("SELECT * FROM sessions WHERE token_hash=?", (_token_hash(token),)).fetchone()
        if s is None or s["revoked"]:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in.", headers={"WWW-Authenticate": "Bearer"})
        if datetime.fromisoformat(s["expires_at"]) <= now_utc():
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Please sign in again.",
                                headers={"WWW-Authenticate": "Bearer"})
        u = con.execute("SELECT * FROM users WHERE id=?", (s["user_id"],)).fetchone()
        if u is None or not u["is_active"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated.")
        user = public_user(u, con)
    user["token"] = token
    return user


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an Admin can do this.")
    return user


def can_access_building(user: dict, building_id: str) -> bool:
    return user["role"] == "admin" or building_id in user["building_ids"]


def check_building(user: dict, building_id: str):
    if not can_access_building(user, building_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{building_id} is not assigned to you.")


# ---------- demo accounts ----------
def _load_saved_passwords() -> dict:
    out = {}
    if CREDENTIALS_FILE.exists():
        for line in CREDENTIALS_FILE.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def ensure_demo_accounts():
    """Create the two demo accounts if missing. Passwords come from environment variables,
    else from backend/demo_credentials.txt, else are generated and written there (git-ignored)."""
    saved = _load_saved_passwords()
    changed = False
    with connect() as con:
        for a in DEMO_ACCOUNTS:
            if con.execute("SELECT 1 FROM users WHERE email=?", (a["email"],)).fetchone():
                continue
            pw = os.getenv(a["env"]) or saved.get(a["email"]) or secrets.token_urlsafe(9)
            if a["email"] not in saved and not os.getenv(a["env"]):
                saved[a["email"]] = pw
                changed = True
            cur = con.execute("INSERT INTO users (email, name, role, password_hash, is_active, is_demo, created_at) VALUES (?,?,?,?,1,1,?)",
                              (a["email"], a["name"], a["role"], hash_password(pw), iso(now_utc())))
            for b in a["buildings"]:
                if con.execute("SELECT 1 FROM buildings WHERE id=?", (b,)).fetchone():
                    con.execute("INSERT OR IGNORE INTO building_assignments VALUES (?,?)", (cur.lastrowid, b))
    if changed:
        CREDENTIALS_FILE.write_text("# HeatShed local demo accounts. Generated on first run. Do NOT commit.\n"
                                    + "".join(f"{k}={v}\n" for k, v in saved.items()))
