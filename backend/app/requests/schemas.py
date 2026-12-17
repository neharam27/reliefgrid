import uuid
from datetime import datetime
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.db.models import RequestStatus, UrgencyLevel
from app.intake.schemas import NeedType, Vulnerable, WaterLevel


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: RequestStatus
    urgency: UrgencyLevel
    urgency_reasons: list[str]
    need_types: list[str]
    vulnerable: list[str]
    people_count: int | None
    water_level: str | None
    description: str | None
    summary_en: str | None
    location_text: str | None
    area: str | None
    lat: float | None
    lng: float | None
    geocode_confidence: float | None
    geocode_source: str | None
    ai_confidence: float | None
    ai_evidence: dict[str, list[str]] | None
    contact_phone: str | None
    review_reasons: list[str]
    is_spam: bool
    is_primary: bool
    cluster_id: uuid.UUID | None
    claimed_by: uuid.UUID | None
    claimed_at: datetime | None
    resolved_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime
    distance_m: float | None = Field(default=None, description="Only for nearby searches")


class ClusterMember(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: RequestStatus
    is_primary: bool
    area: str | None
    summary_en: str | None
    created_at: datetime
    lat: float | None = None
    lng: float | None = None
    people_count: int | None = None
    vulnerable: list[str] = Field(default_factory=list)
    similarity: float | None = Field(
        default=None, description="Cosine similarity of the summary to the primary's, 0 to 1"
    )


class HistoryEntry(BaseModel):
    action: str
    actor_name: str | None = Field(description="Empty for changes made by the system")
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    created_at: datetime


class FieldUpdate(BaseModel):
    """Something a volunteer reported from the task, including what was refused."""

    id: uuid.UUID
    volunteer_name: str
    new_status: RequestStatus
    note: str | None
    photo_url: str | None
    client_time: datetime = Field(description="When they did it, by their phone's clock")
    received_at: datetime
    result: str = Field(description="applied or rejected")


class RequestDetail(RequestOut):
    claimed_by_name: str | None = None
    cluster: list[ClusterMember] = Field(default_factory=list, description="Coordinators only")
    history: list[HistoryEntry] = Field(default_factory=list, description="Coordinators only")
    field_updates: list[FieldUpdate] = Field(default_factory=list, description="Coordinators only")


class RequestPage(BaseModel):
    items: list[RequestOut]
    next_cursor: str | None


class ActionBody(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    version: int | None = Field(default=None, description="Refuse if the request has moved on")


class MergeBody(ActionBody):
    target_cluster_id: uuid.UUID = Field(description="The cluster whose primary absorbs this")


class StatusBody(ActionBody):
    status: RequestStatus


class AssignBody(ActionBody):
    volunteer_id: uuid.UUID


class RequestPatch(BaseModel):
    """Coordinator corrections. Send only the fields to change, plus the version you read."""

    model_config = ConfigDict(extra="forbid")

    version: int
    urgency: UrgencyLevel | None = None
    need_types: list[NeedType] | None = None
    vulnerable: list[Vulnerable] | None = None
    people_count: int | None = Field(default=None, ge=1, le=1000)
    water_level: WaterLevel | None = None
    description: str | None = Field(default=None, max_length=4000)
    summary_en: str | None = Field(default=None, max_length=500)
    location_text: str | None = Field(default=None, max_length=300)
    area: str | None = Field(default=None, max_length=100)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    contact_phone: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if ("lat" in self.model_fields_set) != ("lng" in self.model_fields_set) or (
            (self.lat is None) != (self.lng is None)
        ):
            raise ValueError("lat and lng must be given together")
        for name in ("urgency", "need_types", "vulnerable"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} cannot be empty")
        return self
