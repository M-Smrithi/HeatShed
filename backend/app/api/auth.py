from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.services import auth

router = APIRouter(prefix="/auth", tags=["authentication"])


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=200)
    password: str = Field(..., min_length=1, max_length=200)


class DemoLoginRequest(BaseModel):
    role: str = Field(..., pattern="^(admin|manager)$")


@router.get("/config")
def config():
    """Public: tells the login page whether demo sign-in buttons should appear. Never returns passwords."""
    return {"demo_mode": auth.demo_mode(), "session_hours": auth.session_hours(),
            "demo_accounts": [{"email": a["email"], "name": a["name"], "role": a["role"]} for a in auth.DEMO_ACCOUNTS]
            if auth.demo_mode() else []}


@router.post("/login")
def login(body: LoginRequest):
    return auth.login(body.email, body.password)


@router.post("/demo-login")
def demo_login(body: DemoLoginRequest):
    return auth.demo_login(body.role)


@router.post("/logout")
def logout(request: Request, user: dict = Depends(auth.get_current_user)):
    auth.logout(user["token"], user)
    return {"ok": True}


@router.get("/me")
def me(user: dict = Depends(auth.get_current_user)):
    return {k: v for k, v in user.items() if k != "token"}


@router.post("/forgot-password")
def forgot_password():
    return {"ok": False, "message": "Password reset by email is not set up in this demo. Ask an Admin to reset your password."}
