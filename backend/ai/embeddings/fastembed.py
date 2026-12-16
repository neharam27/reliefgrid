"""A local multilingual model through fastembed (ONNX, no torch). Free, no key."""

import asyncio
from functools import lru_cache
from typing import Any

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


@lru_cache(maxsize=1)
def _model() -> Any:
    # Loaded once per process. The import is here because the package is optional.
    from fastembed import TextEmbedding  # optional extra

    return TextEmbedding(model_name=MODEL)


class FastEmbedEmbedder:
    name = "fastembed"

    def __init__(self) -> None:
        _model()  # fail at start-up, not on the first message

    async def embed(self, texts: list[str]) -> list[list[float]]:
        def run() -> list[list[float]]:
            return [[float(x) for x in vector] for vector in _model().embed(texts)]

        return await asyncio.to_thread(run)
