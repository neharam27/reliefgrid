"""What the language model must return for one message (spec section 8)."""

from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

NeedType = Literal["rescue", "food", "water", "medical", "shelter", "evacuation"]
Vulnerable = Literal["elderly", "child", "pregnant", "disabled"]
WaterLevel = Literal["none", "ankle", "knee", "waist", "chest", "above_head"]

NEED_TYPES: tuple[str, ...] = get_args(NeedType)
VULNERABLE: tuple[str, ...] = get_args(Vulnerable)
WATER_LEVELS: tuple[str, ...] = get_args(WaterLevel)

MAX_SUMMARY_WORDS = 25
# Quotes taken from the message that support a field, so a coordinator can see why.
EvidenceField = Literal["location_text", "need_types", "people_count", "vulnerable", "water_level"]


class Extraction(BaseModel):
    """Structured facts about one help message. Every field is a claim to be checked."""

    model_config = ConfigDict(extra="forbid")

    location_text: str | None = Field(
        default=None,
        description="The place the person names, as written, with no extra words.",
        max_length=200,
    )
    need_types: list[NeedType] = Field(default_factory=list)
    people_count: Annotated[int, Field(ge=1, le=10_000)] | None = Field(
        default=None, description="How many people need help, if the message says."
    )
    vulnerable: list[Vulnerable] = Field(
        default_factory=list, description="Vulnerable people who are with the sender."
    )
    contact_phone: str | None = Field(default=None, max_length=32)
    water_level: WaterLevel | None = Field(
        default=None, description="Depth of floodwater where the sender is, if stated."
    )
    summary_en: str = Field(
        description="Neutral English summary of at most 25 words, with no personal names.",
        max_length=300,
    )
    is_spam: bool = Field(
        description="True for forwarded chains, scams, adverts or anything that is not a request."
    )
    confidence: float = Field(
        ge=0.0, le=1.0, description="How sure you are that these fields match the message."
    )
    evidence: dict[EvidenceField, list[str]] = Field(
        default_factory=dict,
        description="For each field, short exact quotes from the message that support it.",
    )


def extraction_json_schema() -> dict[str, object]:
    """The schema given to a provider as the tool or response format."""
    return Extraction.model_json_schema()
