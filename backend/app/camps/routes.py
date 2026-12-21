"""Relief camps: who can read them, and how a manager keeps theirs up to date."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select

from app.auth.rbac import require_authenticated, require_roles
from app.camps import service
from app.camps.schemas import (
    CampDetail,
    CampOut,
    CampPatch,
    InventoryPut,
    NearbyCamp,
)
from app.db.models import ReliefCamp, User, UserRole
from app.dependencies import ResourcesDep, SessionDep
from app.errors import NotFoundError
from app.realtime.pubsub import Event, publish

router = APIRouter(prefix="/camps", tags=["camps"])

Manager = Annotated[
    User, Depends(require_roles(UserRole.CAMP_MANAGER, UserRole.COORDINATOR, UserRole.ADMIN))
]
OnlyManager = Annotated[User, Depends(require_roles(UserRole.CAMP_MANAGER))]


async def _announce(resources: ResourcesDep, request: Request, camp: CampOut) -> None:
    await publish(
        resources.redis,
        Event(
            type="camp.updated",
            trace_id=getattr(request.state, "trace_id", None),
            audience=["coordinator", "volunteer"],
            data=camp.model_dump(mode="json"),
        ),
    )


@router.get(
    "", summary="Relief camps and their free space", dependencies=[Depends(require_authenticated)]
)
async def list_camps(session: SessionDep) -> list[CampOut]:
    return await service.list_camps(session)


@router.get(
    "/nearest",
    summary="Open camps with a free place, nearest first",
    dependencies=[Depends(require_authenticated)],
)
async def nearest(
    session: SessionDep,
    lat: Annotated[float, Query(ge=-90, le=90, examples=[12.98])],
    lng: Annotated[float, Query(ge=-180, le=180, examples=[80.22])],
    limit: Annotated[int, Query(ge=1, le=10)] = 3,
) -> list[NearbyCamp]:
    return await service.nearest(session, lat, lng, limit)


@router.get("/mine", summary="The camp this manager looks after")
async def mine(user: OnlyManager, session: SessionDep) -> CampDetail:
    camp = await session.scalar(select(ReliefCamp).where(ReliefCamp.manager_id == user.id))
    if camp is None:
        raise NotFoundError("No camp is assigned to you yet. Ask an administrator.")
    return await service.camp_detail(session, camp)


@router.get(
    "/{camp_id}",
    summary="One camp with its stock",
    dependencies=[Depends(require_authenticated)],
)
async def get_camp(camp_id: uuid.UUID, session: SessionDep) -> CampDetail:
    return await service.camp_detail(session, await service.get_camp(session, camp_id))


@router.patch("/{camp_id}", summary="Change occupancy, capacity or whether the camp is open")
async def patch_camp(
    camp_id: uuid.UUID,
    body: CampPatch,
    user: Manager,
    request: Request,
    session: SessionDep,
    resources: ResourcesDep,
) -> CampOut:
    camp = await service.update_camp(
        session, camp_id, body, user, getattr(request.state, "trace_id", None)
    )
    await _announce(resources, request, camp)
    return camp


@router.put("/{camp_id}/inventory", summary="Add or update stock items")
async def put_inventory(
    camp_id: uuid.UUID,
    body: InventoryPut,
    user: Manager,
    request: Request,
    session: SessionDep,
    resources: ResourcesDep,
) -> CampDetail:
    detail = await service.put_inventory(
        session, camp_id, body, user, getattr(request.state, "trace_id", None)
    )
    await _announce(resources, request, CampOut.model_validate(detail.model_dump()))
    return detail


@router.delete("/{camp_id}/inventory", summary="Take an item off the stock list")
async def remove_item(
    camp_id: uuid.UUID,
    item: Annotated[str, Query(min_length=1, max_length=100)],
    user: Manager,
    request: Request,
    session: SessionDep,
    resources: ResourcesDep,
) -> CampDetail:
    detail = await service.remove_item(
        session, camp_id, item, user, getattr(request.state, "trace_id", None)
    )
    await _announce(resources, request, CampOut.model_validate(detail.model_dump()))
    return detail
