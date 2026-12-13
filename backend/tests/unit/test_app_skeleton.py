"""Tracing, problem+json errors, log redaction and settings. No containers needed."""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.logging import redact_tokens
from app.main import create_app


class _Login(BaseModel):
    password: int


def _app() -> FastAPI:
    app = create_app(Settings(_env_file=None, environment="test"))

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    @app.post("/typed")
    async def typed(body: _Login) -> None:
        return None

    return app


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    app = _app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    await app.state.resources.close()


async def test_healthz_request_returns_ok_with_trace_id(http: httpx.AsyncClient) -> None:
    response = await http.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert len(response.headers["X-Trace-Id"]) == 32


async def test_trace_id_valid_header_is_echoed(http: httpx.AsyncClient) -> None:
    response = await http.get("/healthz", headers={"X-Trace-Id": "abc12345-trace"})
    assert response.headers["X-Trace-Id"] == "abc12345-trace"


@pytest.mark.parametrize("hostile", ["short", "x" * 65, "has space here", 'quote"injection'])
async def test_trace_id_invalid_header_is_replaced(http: httpx.AsyncClient, hostile: str) -> None:
    response = await http.get("/healthz", headers={"X-Trace-Id": hostile})
    assert response.headers["X-Trace-Id"] != hostile


async def test_unknown_route_returns_problem_json(http: httpx.AsyncClient) -> None:
    response = await http.get("/nope")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["type"] == "not-found"
    assert body["trace_id"] == response.headers["X-Trace-Id"]


async def test_unhandled_error_returns_500_without_internal_detail(
    http: httpx.AsyncClient,
) -> None:
    response = await http.get("/boom")
    assert response.status_code == 500
    assert response.json()["type"] == "internal-error"
    assert "secret internal detail" not in response.text
    assert response.headers["X-Trace-Id"]


async def test_validation_error_does_not_echo_submitted_value(http: httpx.AsyncClient) -> None:
    response = await http.post("/typed", json={"password": "hunter2-super-secret"})
    assert response.status_code == 422
    assert response.json()["type"] == "validation-error"
    assert "hunter2" not in response.text


async def test_metrics_label_route_template_not_raw_path(http: httpx.AsyncClient) -> None:
    await http.get("/api/v1/definitely-unmatched-123")
    text = (await http.get("/metrics")).text
    assert 'route="unmatched"' in text
    assert "definitely-unmatched-123" not in text


def test_log_redaction_token_query_value_is_hidden() -> None:
    event = redact_tokens(None, "info", {"event": "WebSocket /api/v1/ws?token=eyJabc.def&x=1"})
    assert event["event"] == "WebSocket /api/v1/ws?token=[redacted]&x=1"


def test_settings_placeholder_secret_outside_local_is_refused() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, environment="prod")


def test_env_example_lists_every_setting() -> None:
    example = Path(__file__).parents[3] / ".env.example"
    declared = {
        line.split("=", 1)[0]
        for line in example.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    }
    missing = {name.upper() for name in Settings.model_fields} - declared
    assert not missing, f"add to .env.example: {sorted(missing)}"
