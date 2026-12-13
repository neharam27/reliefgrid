"""Async Alembic environment. Online mode only."""

import asyncio
import logging
from typing import Any

from alembic import context
from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import get_settings
from app.db import models  # noqa: F401 - registers the tables
from app.db.base import Base

config = context.config


def _include_object(obj: Any, name: str | None, type_: str, *_: Any) -> bool:
    return not (type_ == "table" and name == "spatial_ref_sys")  # owned by PostGIS


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_object=_include_object,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_online() -> None:
    # Tests pass the URL in `attributes`; the CLI reads it from the environment.
    url = config.attributes.get("database_url") or get_settings().database_url
    engine = create_async_engine(url, poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("offline migrations are not supported")
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
asyncio.run(_run_online())
