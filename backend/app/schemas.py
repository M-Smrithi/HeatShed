"""Request bodies validated by Pydantic. Responses are plain dicts documented in docs/api."""
from typing import Literal

from pydantic import BaseModel, Field


class AdvanceRequest(BaseModel):
    hours: int = Field(1, ge=1, le=720, description="Simulated hours to move forward")


class AcknowledgeRequest(BaseModel):
    by: str = Field(..., min_length=1, max_length=80, description="Name or role of the person acknowledging")


class AlertConfigUpdate(BaseModel):
    reference_wbgt: float | None = Field(None, ge=15, le=40)
    yellow_offset: float | None = Field(None, ge=0, le=10)
    red_offset: float | None = Field(None, ge=0, le=10)
    persistence_readings: int | None = Field(None, ge=1, le=6)
    clear_margin: float | None = Field(None, ge=0, le=3)
    escalate_after_hours: int | None = Field(None, ge=1, le=12)


Workload = Literal["light", "moderate", "heavy"]
