"""Hashed bag of character trigrams. Similar texts get similar vectors, offline."""

import hashlib
import math
import re
import unicodedata

from ai.embeddings.base import DIMENSIONS


def _trigrams(text: str) -> list[str]:
    folded = " ".join(
        re.sub(r"[^\w\s]", " ", unicodedata.normalize("NFC", text).casefold()).split()
    )
    padded = f"  {folded} "
    return [padded[i : i + 3] for i in range(len(padded) - 2)]


def embed_one(text: str) -> list[float]:
    vector = [0.0] * DIMENSIONS
    for gram in _trigrams(text):
        digest = hashlib.blake2b(gram.encode(), digest_size=4).digest()
        number = int.from_bytes(digest, "big")
        # The sign comes from another bit, so unrelated grams do not all add up.
        vector[number % DIMENSIONS] += 1.0 if (number >> 16) & 1 else -1.0
    norm = math.sqrt(sum(v * v for v in vector))
    return [v / norm for v in vector] if norm else vector


class FakeEmbedder:
    name = "fake"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [embed_one(text) for text in texts]
