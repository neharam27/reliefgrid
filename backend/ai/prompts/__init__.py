"""The extraction prompt: instructions, worked examples and how a message is wrapped."""

import json
from functools import lru_cache
from pathlib import Path

from ai.providers.base import FormFields
from ai.schemas import Extraction

PROMPT_DIR = Path(__file__).parent


@lru_cache
def few_shots() -> list[tuple[str, Extraction]]:
    raw = json.loads((PROMPT_DIR / "fewshots.json").read_text(encoding="utf-8"))
    return [(item["message"], Extraction.model_validate(item["extraction"])) for item in raw]


@lru_cache
def system_prompt() -> str:
    template = (PROMPT_DIR / "extraction_system.md").read_text(encoding="utf-8")
    blocks = [
        f"<message>{wrap_safe(message)}</message>\n"
        f"{json.dumps(extraction.model_dump(mode='json'), ensure_ascii=False)}"
        for message, extraction in few_shots()
    ]
    return template.replace("{examples}", "\n\n".join(blocks))


def wrap_safe(text: str) -> str:
    """A message cannot close the tag it is wrapped in and so escape into the instructions."""
    return text.replace("</message>", "\u2039/message\u203a").replace(
        "<message>", "\u2039message\u203a"
    )


def user_content(text: str, form: FormFields | None) -> str:
    parts = [f"<message>{wrap_safe(text)}</message>"]
    if form is not None:
        known = {
            "location_text": form.location_text,
            "need_types": list(form.need_types),
            "people_count": form.people_count,
            "vulnerable": list(form.vulnerable),
            "water_level": form.water_level,
        }
        parts.append(
            "The person also filled in a form. These fields are certain; do not contradict "
            f"them.\n<form>{json.dumps(known, ensure_ascii=False)}</form>"
        )
    return "\n\n".join(parts)
