from datetime import datetime

from pydantic import BaseModel, Field


class Counters(BaseModel):
    """Cheap enough to push to the dashboard every few seconds."""

    needs_review: int
    open: int
    in_progress: int = Field(description="Claimed, en route or on site")
    resolved: int
    critical_waiting: int = Field(description="Critical and not yet claimed")
    queue_depth: int = Field(description="Messages received but not yet processed")
    failed_messages: int
    median_time_to_claim_seconds: float | None


class HourBucket(BaseModel):
    hour: datetime
    created: int
    claimed: int
    resolved: int


class Bucket(BaseModel):
    label: str
    count: int


class AreaCount(BaseModel):
    area: str
    waiting: int
    total: int


class StatsOverview(BaseModel):
    counters: Counters
    by_status: list[Bucket]
    hourly: list[HourBucket] = Field(description="The last 24 hours, oldest first")
    time_to_claim: list[Bucket]
    by_area: list[AreaCount]
    volunteers_available: int
    camp_free_beds: int
