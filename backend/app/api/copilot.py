"""AI Copilot API. The Anthropic key is read on the server only; responses never include it."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.services.auth import get_current_user
from app.services.copilot import engine

router = APIRouter(prefix="/copilot", tags=["AI Copilot"])


class Msg(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class Context(BaseModel):
    """Hint from the client about what the user is looking at. Never used for authorisation."""
    page: str | None = Field(None, max_length=40)
    building_id: str | None = Field(None, max_length=12)
    measures: list[str] | None = Field(None, max_length=3)
    budget_inr: float | None = None


class ChatBody(BaseModel):
    messages: list[Msg] = Field(..., min_length=1, max_length=30)
    context: Context | None = None


@router.get("/status")
def status(user: dict = Depends(get_current_user)):
    return engine.status()


@router.post("/chat")
def chat(body: ChatBody, user: dict = Depends(get_current_user)):
    msgs = [m.model_dump() for m in body.messages]
    if msgs[-1]["role"] != "user":
        msgs.append({"role": "user", "content": "Continue."})
    return engine.chat(user, msgs, context=body.context.model_dump() if body.context else None)
