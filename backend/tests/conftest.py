"""Shared fixtures. Containers start only when a test asks for something that needs them."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.base import Base
from app.db.models import UserRole
from app.main import create_app
from app.resources import Resources
from tests import factories
from tests.containers import (
    REPO_ROOT,
    elasticmq_container,
    postgres_container,
    redis_container,
)


def alembic_config(database_url: str) -> Config:
    config = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    config.set_main_option("script_location", str(REPO_ROOT / "backend" / "alembic"))
    config.attributes["database_url"] = database_url
    return config


@pytest.fixture(scope="session")
def server_url() -> Iterator[str]:
    with postgres_container() as postgres:
        yield postgres.get_connection_url()


def _create_database(server_url: str, name: str) -> str:
    async def create() -> None:
        engine = create_async_engine(server_url, isolation_level="AUTOCOMMIT")
        async with engine.connect() as connection:
            await connection.execute(text(f"DROP DATABASE IF EXISTS {name}"))
            await connection.execute(text(f"CREATE DATABASE {name}"))
        await engine.dispose()

    asyncio.run(create())
    return f"{server_url.rsplit('/', 1)[0]}/{name}"


@pytest.fixture(scope="session")
def database_url(server_url: str) -> str:
    """A migrated database used by everything except the migration tests."""
    url = _create_database(server_url, "app_test")
    command.upgrade(alembic_config(url), "head")
    return url


@pytest.fixture(scope="session")
def migration_database_url(server_url: str) -> str:
    """Separate, because dropping and recreating types would confuse pooled connections."""
    return _create_database(server_url, "migration_test")


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    with redis_container() as redis:
        yield f"redis://{redis.get_container_host_ip()}:{redis.get_exposed_port(6379)}/0"


@pytest.fixture(scope="session")
def queue_url() -> Iterator[str]:
    with elasticmq_container() as queue:
        yield f"http://{queue.get_container_host_ip()}:{queue.get_exposed_port(9324)}"


@pytest.fixture(scope="session")
def settings(database_url: str, redis_url: str, queue_url: str) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        demo_mode=True,
        database_url=database_url,
        redis_url=redis_url,
        queue_endpoint_url=queue_url,
        aws_access_key_id="test",
        aws_secret_access_key="test",
        bcrypt_rounds=4,
        worker_retry_delay_seconds=0,
    )


@pytest.fixture(scope="session")
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings)
    yield application
    await application.state.resources.close()


async def _truncate(resources: Resources) -> None:
    tables = ", ".join(Base.metadata.tables)
    async with resources.engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    await resources.redis.flushdb()
    await resources.queue.purge()
    await resources.queue.purge(dead_letters=True)


@pytest.fixture
async def clean_state(app: FastAPI) -> AsyncIterator[None]:
    """Leaves the database, Redis and queues empty for the next test."""
    yield
    await _truncate(app.state.resources)


@pytest.fixture
def app_resources(app: FastAPI) -> Resources:
    found: Resources = app.state.resources
    return found


@pytest.fixture
async def db(app: FastAPI, clean_state: None) -> AsyncIterator[AsyncSession]:
    async with app.state.resources.sessions() as session:
        yield session


@pytest.fixture
async def client(app: FastAPI, clean_state: None) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


RoleHeaders = Callable[[UserRole], Awaitable[dict[str, str]]]


@pytest.fixture
def as_role(db: AsyncSession, settings: Settings) -> RoleHeaders:
    """`await as_role(UserRole.COORDINATOR)` gives headers for a new user with that role."""

    async def headers(role: UserRole) -> dict[str, str]:
        user = await factories.make_user(db, role)
        await db.commit()
        return {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}

    return headers
