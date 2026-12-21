import unicodedata
import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# An item key is what somebody typed, made plain: `Rice (25 kg)` becomes `rice_(25_kg)`. It may be
# in any script. Tamil vowel signs are combining marks, so letters alone would not be enough.
ITEM_KEY_LENGTH = 40
_ITEM_PUNCTUATION = frozenset("_-().&'/%+,")


def item_key(value: str) -> str:
    """The stored form of an item's name. Does not check it: see `_readable`."""
    text = unicodedata.normalize("NFC", value).replace("\u200c", "").replace("\u200d", "")
    text = text.replace("\u2019", "'")  # phones type a curly apostrophe
    return "_".join(text.lower().split())


def _readable(key: str) -> bool:
    if not key or len(key) > ITEM_KEY_LENGTH or unicodedata.category(key[0])[0] not in "LN":
        return False
    return all(unicodedata.category(c)[0] in "LMN" or c in _ITEM_PUNCTUATION for c in key)


class CampOut(BaseModel):
    id: uuid.UUID
    name: str
    area: str | None
    address: str | None
    lat: float
    lng: float
    capacity: int
    occupancy: int
    free: int
    is_open: bool
    over_capacity: bool = Field(description="More people than beds. Allowed up to 120%.")
    low_items: list[str]
    updated_at: datetime


class InventoryItem(BaseModel):
    item: str
    quantity: int
    low_threshold: int
    is_low: bool


class CampDetail(CampOut):
    inventory: list[InventoryItem]
    max_occupancy: int = Field(description="The most people the camp may record: 120% of beds")


class NearbyCamp(CampOut):
    distance_m: int


class CampPatch(BaseModel):
    """Change occupancy by an amount (the +/- buttons) or to a number, never both."""

    model_config = ConfigDict(extra="forbid")

    occupancy: int | None = Field(default=None, ge=0, le=100_000)
    occupancy_delta: int | None = Field(default=None, ge=-1000, le=1000)
    capacity: int | None = Field(default=None, ge=1, le=100_000)
    is_open: bool | None = None

    @model_validator(mode="after")
    def _one_change_style(self) -> Self:
        if self.occupancy is not None and self.occupancy_delta is not None:
            raise ValueError("send occupancy or occupancy_delta, not both")
        if all(
            value is None
            for value in (self.occupancy, self.occupancy_delta, self.capacity, self.is_open)
        ):
            raise ValueError("nothing to change")
        return self


class InventoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: str = Field(examples=["water_litres"])
    quantity: int = Field(ge=0, le=1_000_000)
    low_threshold: int = Field(default=0, ge=0, le=1_000_000)

    @field_validator("item")
    @classmethod
    def _plain_key(cls, value: str) -> str:
        key = item_key(value)
        if not _readable(key):
            raise ValueError(
                f"use up to {ITEM_KEY_LENGTH} letters and numbers, starting with one of them"
            )
        return key


class InventoryPut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[InventoryUpdate] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _no_repeats(self) -> Self:
        keys = [entry.item for entry in self.items]
        if len(set(keys)) != len(keys):
            raise ValueError("each item may appear once")
        return self
