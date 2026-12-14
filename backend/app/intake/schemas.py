import uuid
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.auth.schemas import normalise_phone
from app.text import storable_fields

NeedType = Literal["rescue", "food", "water", "medical", "shelter", "evacuation"]
Vulnerable = Literal["elderly", "child", "pregnant", "disabled"]
WaterLevel = Literal["none", "ankle", "knee", "waist", "chest", "above_head"]

_MAX_TEXT = 4000


def _clean_phone(value: str) -> str:
    phone = normalise_phone(value)
    if not (phone.lstrip("+").isdigit() and 10 <= len(phone.lstrip("+")) <= 15):
        raise ValueError("enter a phone number such as +91 90000 00042")
    return phone


class FormSubmission(BaseModel):
    """The public report form. Only a phone number and a description are required."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=100)
    phone: str = Field(max_length=25, examples=["+91 90000 00042"])
    description: str = Field(
        min_length=3,
        max_length=_MAX_TEXT,
        examples=["Water at chest level, two elderly people upstairs, no food"],
    )
    location_text: str | None = Field(
        default=None, max_length=300, examples=["3rd Street, Velachery"]
    )
    lat: float | None = Field(default=None, ge=-90, le=90, examples=[12.9815])
    lng: float | None = Field(default=None, ge=-180, le=180, examples=[80.218])
    people_count: int | None = Field(default=None, ge=1, le=1000)
    need_types: list[NeedType] = Field(default_factory=list, max_length=6)
    vulnerable: list[Vulnerable] = Field(default_factory=list, max_length=4)
    water_level: WaterLevel | None = None

    @model_validator(mode="before")
    @classmethod
    def _keep_the_report(cls, data: Any) -> Any:
        return storable_fields(data)

    @field_validator("phone")
    @classmethod
    def _valid_phone(cls, value: str) -> str:
        return _clean_phone(value)

    @field_validator("description")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("describe what is happening")
        return value.strip()

    @model_validator(mode="after")
    def _pin_is_complete(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat and lng must be given together")
        return self


class WebhookMessage(BaseModel):
    """What a (simulated) SMS or WhatsApp gateway posts."""

    model_config = ConfigDict(populate_by_name=True)

    sender: str = Field(alias="from", max_length=25, examples=["+91 90000 00042"])
    body: str = Field(min_length=1, max_length=_MAX_TEXT)
    message_id: str = Field(min_length=1, max_length=200)
    timestamp: datetime | None = None

    @model_validator(mode="before")
    @classmethod
    def _keep_the_report(cls, data: Any) -> Any:
        return storable_fields(data)

    @field_validator("sender")
    @classmethod
    def _valid_phone(cls, value: str) -> str:
        return _clean_phone(value)


class IntakeAccepted(BaseModel):
    tracking_id: uuid.UUID
    tracking_code: str = Field(examples=["RG-7KQ2M9XA"])
    status_url: str


class WebhookAccepted(IntakeAccepted):
    reply: str = Field(description="The auto-reply a gateway would send back to the sender")


PublicStatus = Literal[
    "received",
    "processing",
    "in_review",
    "open",
    "claimed",
    "en_route",
    "on_site",
    "resolved",
    "could_not_reach",
    "closed",
]


class IntakeStatus(BaseModel):
    """Deliberately coarse: no names, numbers, text or location."""

    tracking_code: str
    status: PublicStatus
    received_at: datetime
    updated_at: datetime
