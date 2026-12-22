from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ReplayState = Literal["idle", "running", "finished", "stopped", "failed"]


class ReplayStart(BaseModel):
    speed: float = Field(default=120, ge=10, le=600, description="Simulated seconds per second")
    count: int = Field(default=600, ge=10, le=2000, description="Messages in the night")
    seed: int | None = Field(default=None, ge=0, le=2**31, description="Omit for a new night")


class ReplayStatus(BaseModel):
    state: ReplayState = "idle"
    run_id: str | None = None
    seed: int | None = None
    count: int = 0
    speed: float = 0
    started_at: datetime | None = None
    sim_seconds: float = Field(default=0, description="Simulated seconds after midnight")
    duration_seconds: int = 0
    sent: int = 0
    failed: int = 0
    approved: int = 0
    claimed: int = 0
    resolved: int = 0
    curve: list[int] = Field(default_factory=list, description="Planned messages per bucket")
    rain: list[float] = Field(default_factory=list, description="Rain in mm/h per bucket")
