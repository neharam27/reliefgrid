"""Claude through the Messages API, forced to answer by calling one tool."""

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
            content = user_content(text, form)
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
                    "max_tokens": MAX_TOKENS,
                    "temperature": 0,
                    "system": system_prompt(),
                    "messages": [{"role": "user", "content": content}],
                    "tools": [
                        {
                            "name": TOOL,
                            "description": "Record the facts found in the message.",
                            "input_schema": extraction_json_schema(),
                        }
                    ],
                    "tool_choice": {"type": "tool", "name": TOOL},
                },
            )
            return _tool_input(payload)

        return merge_form(await validated(ask), form)


def _tool_input(payload: dict[str, Any]) -> object:
    for block in payload.get("content", []):
        if block.get("type") == "tool_use" and block.get("name") == TOOL:
            return block.get("input")
    raise ProviderError("the answer contained no tool call")
