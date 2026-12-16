"""The interface every language-model provider implements."""

from dataclasses import dataclass
from typing import Protocol

from ai.schemas import Extraction


class ProviderError(Exception):
    """The provider could not give a usable answer. The worker retries the message."""


@dataclass(frozen=True)
class FormFields:
    """What the web form already knows. These win over anything the model reads."""

    description: str | None = None
    location_text: str | None = None
    need_types: tuple[str, ...] = ()
    people_count: int | None = None
    vulnerable: tuple[str, ...] = ()
    water_level: str | None = None
    phone: str | None = None


class LLMProvider(Protocol):
    name: str

    async def extract(self, text: str, form: FormFields | None = None) -> Extraction: ...


def merge_form(extraction: Extraction, form: FormFields | None) -> Extraction:
    """Form fields win. Lists are unioned, because a person may know more than they ticked."""
    if form is None:
        return extraction
    update: dict[str, object] = {}
    if form.location_text:
        update["location_text"] = form.location_text
    if form.people_count is not None:
        update["people_count"] = form.people_count
    if form.water_level:
        update["water_level"] = form.water_level
    if form.phone:
        update["contact_phone"] = form.phone
    if form.need_types:
        update["need_types"] = list(dict.fromkeys([*form.need_types, *extraction.need_types]))
    if form.vulnerable:
        update["vulnerable"] = list(dict.fromkeys([*form.vulnerable, *extraction.vulnerable]))
    return extraction.model_copy(update=update)
