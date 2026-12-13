"""The migration is reversible and matches the models."""

import asyncio
from typing import Any

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import models  # noqa: F401
from app.db.base import Base
from tests.conftest import alembic_config


def _query(url: str, sql: str) -> list[Any]:
    async def run() -> list[Any]:
        engine = create_async_engine(url)
        async with engine.connect() as connection:
            rows = (await connection.execute(text(sql))).scalars().all()
        await engine.dispose()
        return list(rows)

    return asyncio.run(run())


def _tables(url: str) -> set[str]:
    return set(_query(url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")) - {
        "spatial_ref_sys",
        "alembic_version",
    }


def test_migration_up_down_up_succeeds(migration_database_url: str) -> None:
    config = alembic_config(migration_database_url)
    command.upgrade(config, "head")
    assert _tables(migration_database_url) == set(Base.metadata.tables)

    command.downgrade(config, "base")
    assert _tables(migration_database_url) == set()
    assert (
        _query(migration_database_url, "SELECT typname FROM pg_type WHERE typname = 'user_role'")
        == []
    )

    command.upgrade(config, "head")
    assert _tables(migration_database_url) == set(Base.metadata.tables)


def test_migration_matches_models(migration_database_url: str) -> None:
    command.upgrade(alembic_config(migration_database_url), "head")

    def diff(connection: Connection) -> list[Any]:
        context = MigrationContext.configure(
            connection,
            opts={
                "compare_type": True,
                "include_object": lambda obj, name, type_, *_: (
                    not (type_ == "table" and name == "spatial_ref_sys")
                ),
            },
        )
        return list(compare_metadata(context, Base.metadata))

    async def run() -> list[Any]:
        engine = create_async_engine(migration_database_url)
        async with engine.connect() as connection:
            result = await connection.run_sync(diff)
        await engine.dispose()
        return result

    assert asyncio.run(run()) == []


def test_migration_creates_required_indexes(migration_database_url: str) -> None:
    command.upgrade(alembic_config(migration_database_url), "head")
    definitions = "\n".join(
        _query(
            migration_database_url, "SELECT indexdef FROM pg_indexes WHERE schemaname = 'public'"
        )
    )
    for fragment in (
        "USING gist (location)",
        "USING hnsw (embedding vector_cosine_ops)",
        "(claimed_by, status)",
        "(processing_status, received_at)",
        "(entity_type, entity_id, created_at)",
    ):
        assert fragment in definitions
    assert "WHERE (status = ANY" in definitions  # the partial index on active requests
