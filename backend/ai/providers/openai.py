"""OpenAI chat completions with a JSON-schema response format."""

import json
from typing import Any

import httpx

from ai.prompts import system_prompt, user_content
from ai.providers.base import FormFields, ProviderError, merge_form
from ai.providers.http import TIMEOUT_SECONDS, post_with_retries, validated
from ai.schemas import Extraction, extraction_json_schema

API_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider:
    name = "openai"

    def __init__(
        self,
        api_key: str,
        model: str,
        client: httpx.AsyncClient | None = None,
        url: str = API_URL,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._timeout = timeout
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
                headers={"authorization": f"Bearer {self._key}"},
                body={
                    "model": self._model,
                    "temperature": 0,
                    "messages": [
                        {"role": "system", "content": system_prompt()},
                        {"role": "user", "content": content},
                    ],
                    # Not strict: strict mode needs every property required, and ours are
                    # optional. The answer is validated with Pydantic either way.
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {
                            "name": "extraction",
                            "schema": _all_required(extraction_json_schema()),
                            "strict": False,
                        },
                    },
                },
                timeout=self._timeout,
            )
            return _message_json(payload)

        return merge_form(await validated(ask), form)


def _message_json(payload: dict[str, Any]) -> object:
    try:
        return json.loads(payload["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        raise ProviderError("the answer was not valid JSON") from error


def _all_required(schema: dict[str, Any]) -> dict[str, Any]:
    """The schema with every property listed as required.

    Optional fields are left out by smaller models when the server forces the output to fit the
    schema: a local 8B model returned only the three required fields on every message, so no need
    or vulnerable person was ever found. A field with nothing to report is still allowed to be
    null, and the answer is validated with Pydantic as before.
    """
    return {**schema, "required": list(schema["properties"])}
