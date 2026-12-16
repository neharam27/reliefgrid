from typing import Protocol

DIMENSIONS = 384  # ADR-001


class Embedder(Protocol):
    name: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
