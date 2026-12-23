"""The real providers against recorded-shape HTTP answers. No live calls, ever."""

import json
from typing import Any

import httpx
import pytest
import respx

from ai.providers import ProviderError, build_provider
from ai.providers.anthropic import API_URL as ANTHROPIC_URL
from ai.providers.anthropic import AnthropicProvider
from ai.providers.base import FormFields
from ai.providers.fake import FakeProvider
from ai.providers.openai import API_URL as OPENAI_URL
from ai.providers.openai import OpenAIProvider
from app.config import Settings

GOOD = {
    "location_text": "Velachery",
    "need_types": ["rescue"],
    "people_count": 4,
    "vulnerable": ["child"],
    "water_level": "chest",
    "summary_en": "Four people including a child need rescue in Velachery.",
    "is_spam": False,
    "confidence": 0.9,
    "evidence": {"location_text": ["Velachery"]},
}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_: float) -> None:
        return None

    monkeypatch.setattr("ai.providers.http.asyncio.sleep", instant)


def anthropic_reply(payload: object = GOOD) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "content": [
                {"type": "text", "text": "ok"},
                {"type": "tool_use", "name": "record_extraction", "input": payload},
            ]
        },
    )


def openai_reply(payload: object = GOOD) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})


@respx.mock
async def test_anthropic_asks_for_a_forced_tool_call_and_returns_the_extraction() -> None:
    route = respx.post(ANTHROPIC_URL).mock(return_value=anthropic_reply())
    provider = AnthropicProvider("sk-test", "claude-test")

    result = await provider.extract("Velachery 4 peru, chest level thanni")

    assert result.people_count == 4
    assert result.need_types == ["rescue"]
    sent = route.calls.last.request
    body: dict[str, Any] = json.loads(sent.content)
    assert sent.headers["x-api-key"] == "sk-test"
    assert body["model"] == "claude-test"
    assert body["tool_choice"] == {"type": "tool", "name": "record_extraction"}
    assert body["tools"][0]["input_schema"]["properties"]["need_types"]
    assert "untrusted data" in body["system"]
    assert body["messages"][0]["content"].startswith("<message>Velachery")
    # Haiku 5.5 and API version 2026-10-21 reject sampling parameters.
    assert not {"temperature", "top_p", "top_k"} & body.keys()


@respx.mock
@pytest.mark.parametrize(
    "model",
    ["claude-sonnet-5-6", "claude-opus-5-5", "claude-fable-5-2", "claude-mythos-5-1"],
)
async def test_anthropic_does_not_force_a_tool_call_on_models_that_reject_it(model: str) -> None:
    route = respx.post(ANTHROPIC_URL).mock(return_value=anthropic_reply())

    result = await AnthropicProvider("k", model).extract("Velachery 4 peru")

    assert result.people_count == 4
    body: dict[str, Any] = json.loads(route.calls.last.request.content)
    assert body["tool_choice"] == {"type": "auto"}
    assert "calling the record_extraction tool" in body["messages"][0]["content"]
    assert body["max_tokens"] > 1024  # room to think first
    assert "temperature" not in body


@respx.mock
@pytest.mark.parametrize(
    "model", ["claude-haiku-5-5", "claude-haiku-4-5-20251001", "claude-opus-5"]
)
async def test_anthropic_forces_the_tool_call_where_it_is_accepted(model: str) -> None:
    route = respx.post(ANTHROPIC_URL).mock(return_value=anthropic_reply())

    await AnthropicProvider("k", model).extract("Velachery 4 peru")

    body: dict[str, Any] = json.loads(route.calls.last.request.content)
    assert body["tool_choice"] == {"type": "tool", "name": "record_extraction"}
    assert "calling the record_extraction tool" not in body["messages"][0]["content"]


@respx.mock
async def test_anthropic_names_a_refusal_instead_of_calling_it_a_missing_tool_call() -> None:
    respx.post(ANTHROPIC_URL).mock(
        return_value=httpx.Response(
            200,
            json={"content": [], "stop_reason": "refusal", "stop_details": {"category": "bio"}},
        )
    )
    with pytest.raises(ProviderError, match=r"declined the request.*bio"):
        await AnthropicProvider("k", "claude-haiku-5-5").extract("text")


@respx.mock
async def test_anthropic_form_fields_win() -> None:
    respx.post(ANTHROPIC_URL).mock(return_value=anthropic_reply())
    result = await AnthropicProvider("k", "m").extract(
        "text", FormFields(people_count=9, location_text="Adyar")
    )
    assert (result.people_count, result.location_text) == (9, "Adyar")


@respx.mock
async def test_anthropic_retries_rate_limits_and_server_errors() -> None:
    route = respx.post(ANTHROPIC_URL).mock(
        side_effect=[httpx.Response(429), httpx.Response(529), anthropic_reply()]
    )
    result = await AnthropicProvider("k", "m").extract("text")
    assert result.confidence == 0.9
    assert route.call_count == 3


@respx.mock
async def test_anthropic_gives_up_after_two_retries() -> None:
    route = respx.post(ANTHROPIC_URL).mock(return_value=httpx.Response(503))
    with pytest.raises(ProviderError, match="503"):
        await AnthropicProvider("k", "m").extract("text")
    assert route.call_count == 3


@respx.mock
async def test_anthropic_does_not_retry_a_bad_request() -> None:
    route = respx.post(ANTHROPIC_URL).mock(return_value=httpx.Response(400, text="secret echo"))
    with pytest.raises(ProviderError) as info:
        await AnthropicProvider("k", "m").extract("text")
    assert route.call_count == 1
    assert "secret echo" not in str(info.value)  # an error body can quote the message


@respx.mock
async def test_anthropic_retries_once_when_the_answer_does_not_validate() -> None:
    route = respx.post(ANTHROPIC_URL).mock(
        side_effect=[anthropic_reply({**GOOD, "confidence": 7}), anthropic_reply()]
    )
    result = await AnthropicProvider("k", "m").extract("text")
    assert result.confidence == 0.9
    retry_body = json.loads(route.calls.last.request.content)
    assert "rejected" in retry_body["messages"][0]["content"]
    assert "confidence" in retry_body["messages"][0]["content"]


@respx.mock
async def test_anthropic_fails_when_the_answer_is_invalid_twice() -> None:
    respx.post(ANTHROPIC_URL).mock(return_value=anthropic_reply({"nonsense": True}))
    with pytest.raises(ProviderError, match="schema"):
        await AnthropicProvider("k", "m").extract("text")


@respx.mock
async def test_anthropic_fails_without_a_tool_call() -> None:
    respx.post(ANTHROPIC_URL).mock(
        return_value=httpx.Response(200, json={"content": [{"type": "text", "text": "hi"}]})
    )
    with pytest.raises(ProviderError, match="no tool call"):
        await AnthropicProvider("k", "m").extract("text")


@respx.mock
async def test_anthropic_network_failure_is_a_provider_error() -> None:
    respx.post(ANTHROPIC_URL).mock(side_effect=httpx.ConnectTimeout("slow"))
    with pytest.raises(ProviderError, match="network"):
        await AnthropicProvider("k", "m").extract("text")


@respx.mock
async def test_openai_uses_a_json_schema_response_format() -> None:
    route = respx.post(OPENAI_URL).mock(return_value=openai_reply())
    result = await OpenAIProvider("sk-test", "gpt-test").extract("text")
    assert result.water_level == "chest"
    sent = route.calls.last.request
    body = json.loads(sent.content)
    assert sent.headers["authorization"] == "Bearer sk-test"
    assert body["response_format"]["type"] == "json_schema"
    assert body["messages"][0]["role"] == "system"
    assert "untrusted data" in body["messages"][0]["content"]
    # Every field is required, or a small model that is forced to fit the schema leaves out
    # the optional ones; the answer may still say null.
    schema = body["response_format"]["json_schema"]["schema"]
    assert set(schema["required"]) == set(schema["properties"])


@respx.mock
async def test_openai_retries_then_validates() -> None:
    route = respx.post(OPENAI_URL).mock(
        side_effect=[
            httpx.Response(500),
            openai_reply({**GOOD, "need_types": ["boat"]}),
            openai_reply(),
        ]
    )
    result = await OpenAIProvider("k", "m").extract("text")
    assert result.need_types == ["rescue"]
    assert route.call_count == 3


@respx.mock
async def test_openai_malformed_json_is_a_provider_error() -> None:
    respx.post(OPENAI_URL).mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]})
    )
    with pytest.raises(ProviderError, match="JSON"):
        await OpenAIProvider("k", "m").extract("text")


def test_provider_is_chosen_from_settings() -> None:
    assert isinstance(build_provider(Settings(llm_provider="fake")), FakeProvider)
    assert isinstance(
        build_provider(Settings(llm_provider="anthropic", anthropic_api_key="k")),
        AnthropicProvider,
    )
    assert isinstance(
        build_provider(Settings(llm_provider="openai", openai_api_key="k")),
        OpenAIProvider,
    )


def test_a_real_provider_without_a_key_refuses_to_start() -> None:
    with pytest.raises(ProviderError, match="ANTHROPIC_API_KEY"):
        build_provider(Settings(llm_provider="anthropic", anthropic_api_key=None))
    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        build_provider(Settings(llm_provider="openai", openai_api_key=None))


@respx.mock
async def test_openai_can_be_pointed_at_a_server_on_this_machine_and_given_longer_to_answer() -> (
    None
):
    local = "http://127.0.0.1:11434/v1"
    route = respx.post(f"{local}/chat/completions").mock(return_value=openai_reply())
    settings = Settings(
        llm_provider="openai",
        openai_api_key="not-used-by-ollama",
        openai_base_url=local + "/",  # a trailing slash is forgiven
        llm_timeout_seconds=300,
    )

    extraction = await build_provider(settings).extract("Velachery thanni")

    assert extraction.need_types == ["rescue"]
    assert route.call_count == 1
    assert route.calls[0].request.extensions["timeout"]["read"] == 300
