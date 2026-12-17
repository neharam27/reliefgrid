"""The volunteer app's two calls: fetch what changed, and send what was done offline."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.dependencies import ResourcesDep, SessionDep
from app.requests.routes import Volunteer
from app.sync import service
from app.sync.schemas import MAX_KNOWN, BatchResult, SyncTasks, UpdateBatch

router = APIRouter(prefix="/sync", tags=["sync"])


@router.get("/tasks", summary="My tasks and the open ones nearby")
async def tasks(
    user: Volunteer,
    session: SessionDep,
    since: AwareDatetime | None = None,
    known: Annotated[list[uuid.UUID] | None, Query(max_length=MAX_KNOWN)] = None,
) -> SyncTasks:
    return await service.tasks(session, user, since, known or [])


@router.post("/updates", summary="Send what was done, possibly while offline")
async def updates(
    batch: UpdateBatch, user: Volunteer, session: SessionDep, resources: ResourcesDep
) -> BatchResult:
    results = await service.apply_updates(
        session, resources.redis, resources.settings.upload_dir, user, batch.items
    )
    return BatchResult(results=results)
