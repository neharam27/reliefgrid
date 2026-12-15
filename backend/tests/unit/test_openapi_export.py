"""The frontend's types come from a committed copy of the API description; keep it current."""

from pathlib import Path

import pytest

from scripts.export_openapi import openapi_document

COMMITTED = Path(__file__).parents[3] / "frontend" / "openapi.json"


def test_committed_openapi_matches_the_application() -> None:
    if not COMMITTED.parent.exists():  # pragma: no cover - backend checked out alone
        pytest.skip("no frontend directory")
    assert COMMITTED.read_text(encoding="utf-8") == openapi_document(), (
        "run: uv run python -m scripts.export_openapi, then pnpm gen:api in frontend/"
    )
