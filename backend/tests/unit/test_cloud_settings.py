"""The cloud configuration must use the names the app reads, and the AWS defaults must be right."""

import re
from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.queue.sqs import SQSQueue

COMPUTE = Path(__file__).parents[3] / "infra" / "modules" / "compute" / "main.tf"


def _environment_names() -> set[str]:
    """Every variable Terraform gives a container: capitals before an equals sign."""
    text = COMPUTE.read_text(encoding="utf-8")
    return set(re.findall(r"^\s+([A-Z][A-Z0-9_]+)\s*=", text, flags=re.MULTILINE))


def test_every_variable_terraform_sets_is_a_setting_the_app_reads() -> None:
    names = _environment_names()
    assert {
        "DATABASE_URL",
        "UPLOAD_BUCKET",
        "QUEUE_ENDPOINT_URL",
    } <= names  # the pattern found them
    unknown = names - {name.upper() for name in Settings.model_fields}
    assert not unknown, f"Terraform sets variables the app ignores: {sorted(unknown)}"


async def test_an_empty_queue_endpoint_means_real_sqs(monkeypatch: pytest.MonkeyPatch) -> None:
    """The default is the local queue, so the cloud sets it empty; empty is not a URL."""
    seen: dict[str, Any] = {}

    class StopError(Exception):
        pass

    def client(self: object, service: str, **options: Any) -> None:
        seen.update(options)
        raise StopError

    monkeypatch.setattr("aioboto3.Session.client", client)
    queue = SQSQueue(Settings(queue_endpoint_url="", environment="test"))
    with pytest.raises(StopError):
        await queue.ping()
    assert seen["endpoint_url"] is None
