"""OpenAI embeddings, asked for 384 dimensions so the schema stays the same."""

import httpx

from ai.embeddings.base import DIMENSIONS
from ai.providers.base import ProviderError
from ai.providers.http import post_with_retries

API_URL = "https://api.openai.com/v1/embeddings"
MODEL = "text-embedding-3-small"


class OpenAIEmbedder:
    name = "openai"

    def __init__(
        self, api_key: str, client: httpx.AsyncClient | None = None, url: str = API_URL
    ) -> None:
        self._key = api_key
        self._client = client or httpx.AsyncClient()
        self._url = url

    async def embed(self, texts: list[str]) -> list[list[float]]:
        payload = await post_with_retries(
            self._client,
            self._url,
            headers={"authorization": f"Bearer {self._key}"},
            body={"model": MODEL, "input": texts, "dimensions": DIMENSIONS},
        )
        try:
            vectors = [
                item["embedding"] for item in sorted(payload["data"], key=lambda i: i["index"])
            ]
        except (KeyError, TypeError) as error:
            raise ProviderError("the embeddings answer was malformed") from error
        if len(vectors) != len(texts) or any(len(v) != DIMENSIONS for v in vectors):
            raise ProviderError("the embeddings answer had the wrong shape")
        return [[float(x) for x in v] for v in vectors]
