import re
import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# An item key is a plain word such as `water_litres`, so the screen can show it and a typo
# cannot create an item nobody can read.
_ITEM_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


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
        key = value.strip().lower().replace(" ", "_")
        if not _ITEM_KEY.match(key):
            raise ValueError("use letters, digits and underscores, such as water_litres")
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
