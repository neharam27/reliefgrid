from ai.embeddings.base import DIMENSIONS, Embedder
from ai.providers.base import ProviderError
from app.config import Settings

__all__ = ["DIMENSIONS", "Embedder", "build_embedder"]


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedder == "fastembed":
        from ai.embeddings.fastembed import FastEmbedEmbedder

        try:
            return FastEmbedEmbedder()
        except ModuleNotFoundError as error:
            raise ProviderError(
                "EMBEDDER=fastembed needs the optional package (uv sync --extra embeddings). "
                "The Docker image does not include it."
            ) from error
    if settings.embedder == "openai":
        from ai.embeddings.openai import OpenAIEmbedder

        if settings.openai_api_key is None:
            raise ProviderError("EMBEDDER=openai needs OPENAI_API_KEY")
        return OpenAIEmbedder(settings.openai_api_key.get_secret_value())
    from ai.embeddings.fake import FakeEmbedder

    return FakeEmbedder()
