"""Claude through the Messages API, answering by calling one tool.

Written from the API docs, never run against the live API (the account has no credits). Three
things the docs say that shape the request:

- Haiku 5.5 and API version 2026-10-21 reject `temperature`, so it is not sent.
- Some models return a 400 for a forced tool call (see `FORCED_TOOL_UNSUPPORTED`). For those the
  call is asked for in the message instead and `tool_choice` stays `auto`.
- A declined request comes back with `stop_reason: "refusal"`, not an error status.
"""

from typing import Any

import httpx

from ai.prompts import system_prompt, user_content
from ai.providers.base import FormFields, ProviderError, merge_form
from ai.providers.http import post_with_retries, validated
from ai.schemas import Extraction, extraction_json_schema

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
TOOL = "record_extraction"
MAX_TOKENS = 1024
# Without a forced call the model may think first, and thinking counts towards max_tokens.
MAX_TOKENS_WHEN_NOT_FORCED = 4096
# Model-id prefixes that return a 400 for tool_choice "tool" or "any" (docs: "Define tools").
FORCED_TOOL_UNSUPPORTED = (
    "claude-fable-5-1",
    "claude-fable-5-2",
    "claude-mythos-5-1",
    "claude-mythos-5-2",
    "claude-opus-5-5",
    "claude-opus-5-6",
    "claude-sonnet-5-5",
    "claude-sonnet-5-6",
)


def can_force_tool(model: str) -> bool:
    return not model.startswith(FORCED_TOOL_UNSUPPORTED)


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        api_key: str,
        model: str,
        client: httpx.AsyncClient | None = None,
        url: str = API_URL,
    ) -> None:
        self._key = api_key
        self._model = model
        self._client = client or httpx.AsyncClient()
        self._url = url

    async def extract(self, text: str, form: FormFields | None = None) -> Extraction:
        async def ask(complaint: str | None) -> object:
            forced = can_force_tool(self._model)
            content = user_content(text, form)
            if not forced:
                content += f"\n\nAnswer by calling the {TOOL} tool."
            if complaint:
                content += f"\n\nYour previous answer was rejected: {complaint}. Try again."
            payload = await post_with_retries(
                self._client,
                self._url,
                headers={
                    "x-api-key": self._key,
                    "anthropic-version": API_VERSION,
                    "content-type": "application/json",
                },
                body={
                    "model": self._model,
                    "max_tokens": MAX_TOKENS if forced else MAX_TOKENS_WHEN_NOT_FORCED,
                    "system": system_prompt(),
                    "messages": [{"role": "user", "content": content}],
                    "tools": [
                        {
                            "name": TOOL,
                            "description": "Record the facts found in the message.",
                            "input_schema": extraction_json_schema(),
                        }
                    ],
                    "tool_choice": {"type": "tool", "name": TOOL} if forced else {"type": "auto"},
                },
            )
            return _tool_input(payload)

        return merge_form(await validated(ask), form)


def _tool_input(payload: dict[str, Any]) -> object:
    if payload.get("stop_reason") == "refusal":
        category = (payload.get("stop_details") or {}).get("category", "unknown")
        raise ProviderError(f"the model declined the request (category: {category})")
    for block in payload.get("content", []):
        if block.get("type") == "tool_use" and block.get("name") == TOOL:
            return block.get("input")
    raise ProviderError("the answer contained no tool call")
