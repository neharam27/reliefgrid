"""Start, stop and follow a flood replay. Mounted only when DEMO_MODE is true."""

import asyncio
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request

from app.auth.rbac import require_roles
from app.db.models import UserRole
from app.demo.replay import control
from app.demo.replay.schemas import ReplayStart, ReplayStatus
from app.demo.replay.state import ReplayStore
from app.dependencies import ResourcesDep, SessionDep
from app.errors import ConflictError

Staff = require_roles(UserRole.ADMIN, UserRole.COORDINATOR)

router = APIRouter(prefix="/demo/replay", tags=["demo"], dependencies=[Depends(Staff)])


@router.post("/start", status_code=202, summary="Replay a flood night")
async def start(
    request: Request,
    session: SessionDep,
    resources: ResourcesDep,
    options: Annotated[ReplayStart | None, None] = None,
) -> ReplayStatus:
    await control.accounts(session)  # refuse now, not from the background
    night, status = control.plan(options or ReplayStart())
    store = ReplayStore(resources.redis)
    assert status.run_id is not None  # noqa: S101 - plan() always sets it
    if not await store.acquire(status.run_id):
        raise ConflictError("A replay is already running. Stop it first.")
    # Saved, not announced: the first live report comes once the last night is cleared.
    await store.save(status)

    app = request.app

    async def run() -> None:
        # Through the app itself: the same routes, checks and limits as any other caller.
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://replay", timeout=30
        ) as client:
            await control.play(resources, client, night, status.model_copy())

    task = asyncio.create_task(run())
    app.state.replays.add(task)
    task.add_done_callback(app.state.replays.discard)
    return status


@router.post("/stop", summary="Stop the running replay")
async def stop(resources: ResourcesDep) -> ReplayStatus:
    store = ReplayStore(resources.redis)
    status = await store.load()
    if status.state == "running" and status.run_id:
        await store.request_stop(status.run_id)
    return status


@router.get("/status", summary="Where the replay has got to")
async def get_status(resources: ResourcesDep) -> ReplayStatus:
    return await ReplayStore(resources.redis).load()
