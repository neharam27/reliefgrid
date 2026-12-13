"""Shared fixtures. Containers start only when a test asks for something that needs them."""

from collections.abc import Iterator

import pytest
from alembic.config import Config

from tests.containers import REPO_ROOT, postgres_container


def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "backend" / "alembic"))
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with postgres_container() as postgres:
        yield postgres.get_connection_url()
