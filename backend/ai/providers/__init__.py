"""Choosing the provider from settings."""

from ai.providers.base import FormFields, LLMProvider, ProviderError
from app.config import Settings

__all__ = ["FormFields", "LLMProvider", "ProviderError", "build_provider"]


def build_provider(settings: Settings) -> LLMProvider:
    # Imported here so the fake provider never pulls in an HTTP stack it does not use.
    if settings.llm_provider == "anthropic":
        from ai.providers.anthropic import AnthropicProvider

        if settings.anthropic_api_key is None:
            raise ProviderError("LLM_PROVIDER=anthropic needs ANTHROPIC_API_KEY")
        return AnthropicProvider(settings.anthropic_api_key.get_secret_value(), settings.llm_model)
    if settings.llm_provider == "openai":
        from ai.providers.openai import OpenAIProvider

        if settings.openai_api_key is None:
            raise ProviderError("LLM_PROVIDER=openai needs OPENAI_API_KEY")
        return OpenAIProvider(
            settings.openai_api_key.get_secret_value(),
            settings.llm_model,
            url=settings.openai_base_url.rstrip("/") + "/chat/completions",
            timeout=settings.llm_timeout_seconds,
        )
    from ai.providers.fake import FakeProvider

    return FakeProvider()
