"""HeatAction API. Facility Managers work on their own buildings; Admins verify and cancel."""
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.db import connect
from app.services import actions
from app.services.auth import audit, check_building, get_current_user

router = APIRouter(prefix="/actions", tags=["HeatAction"])
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date(v):
    if v is not None and not DATE.match(v):
        raise ValueError("Use YYYY-MM-DD")
    return v


class NewAction(BaseModel):
    building_id: str = Field(..., max_length=12)
    plan_id: int | None = None
    alert_id: int | None = None
    title: str | None = Field(None, max_length=140)
    description: str | None = Field(None, max_length=3000)
    measures: list[str] = Field([], max_length=6)
    kind: Literal["retrofit", "control", "maintenance", "other"] | None = None
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    assignee_id: int | None = None
    due_date: str | None = None
    estimated_cost: float | None = Field(None, ge=0, le=1e9)

    @field_validator("due_date")
    @classmethod
    def _due(cls, v):
        return _date(v)


class EditAction(BaseModel):
    title: str | None = Field(None, min_length=3, max_length=140)
    description: str | None = Field(None, max_length=3000)
    priority: Literal["low", "medium", "high", "critical"] | None = None
    due_date: str | None = None
    assignee_id: int | None = None

    @field_validator("due_date")
    @classmethod
    def _due(cls, v):
        return _date(v)


class TransitionBody(BaseModel):
    action: Literal["start", "block", "complete", "verify", "reopen", "cancel"]
    reason: str | None = Field(None, max_length=1000)
    apply_to_model: bool = False
    verify_pass: bool | None = None


class CommentBody(BaseModel):
    body: str = Field(..., min_length=1, max_length=2000)


def _scope(user):
    return None if user["role"] == "admin" else user["building_ids"]


def _err(e: actions.ActionError):
    raise HTTPException(e.status, str(e))


def _checked(aid, user):
    with connect() as con:
        d = actions.get(con, aid)
    if d is None:
        raise HTTPException(404, "Work order not found")
    check_building(user, d["building_id"])
    return d


@router.get("")
def list_all(status: str | None = Query(None, pattern="^(open|todo|in_progress|blocked|done|verified|reopened|cancelled)$"),
             priority: str | None = Query(None, pattern="^(low|medium|high|critical)$"), building_id: str | None = None,
             assignee_id: int | None = None, overdue: bool = False, q: str | None = Query(None, max_length=60),
             user: dict = Depends(get_current_user)):
    if building_id:
        check_building(user, building_id)
    return actions.list_actions(_scope(user), status, priority, building_id, assignee_id, overdue, q)


@router.get("/summary")
def summary(user: dict = Depends(get_current_user)):
    return actions.summary(_scope(user))


@router.get("/{aid}")
def one(aid: int, user: dict = Depends(get_current_user)):
    return _checked(aid, user)


@router.get("/{aid}/verification")
def verification(aid: int, user: dict = Depends(get_current_user)):
    _checked(aid, user)
    return actions.preview_verification(aid)


@router.post("", status_code=201)
def create(body: NewAction, user: dict = Depends(get_current_user)):
    check_building(user, body.building_id)
    try:
        d = actions.create(user, body.model_dump())
    except actions.ActionError as e:
        _err(e)
    with connect() as con:
        audit(con, user, "action_create", "action", d["id"], {"building_id": d["building_id"], "measures": d["measures"], "plan_id": d["plan_id"]})
    return d


@router.patch("/{aid}")
def edit(aid: int, body: EditAction, user: dict = Depends(get_current_user)):
    _checked(aid, user)
    v = body.model_dump(exclude_unset=True)
    try:
        d = actions.update(aid, user, v)
    except actions.ActionError as e:
        _err(e)
    with connect() as con:
        audit(con, user, "action_update", "action", aid, v)
    return d


@router.post("/{aid}/transition")
def transition(aid: int, body: TransitionBody, user: dict = Depends(get_current_user)):
    _checked(aid, user)
    try:
        d = actions.transition(aid, user, body.action, body.reason, body.apply_to_model, body.verify_pass)
    except actions.ActionError as e:
        _err(e)
    with connect() as con:
        audit(con, user, f"action_{body.action}", "action", aid, {"reason": body.reason, "apply_to_model": body.apply_to_model})
    return d


@router.post("/{aid}/comments", status_code=201)
def comment(aid: int, body: CommentBody, user: dict = Depends(get_current_user)):
    _checked(aid, user)
    return actions.comment(aid, user, body.body.strip())
