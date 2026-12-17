"""Working with help requests. Every route here needs a login."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from app.audit import service as audit
from app.auth.rbac import require_roles
from app.db.models import RequestStatus, UrgencyLevel, User, UserRole
from app.dependencies import ResourcesDep, SessionDep
from app.errors import InvalidTransitionError, NotFoundError
from app.intake.schemas import NeedType
from app.requests import queries, service
from app.requests.schemas import (
    ActionBody,
    AssignBody,
    ClusterMember,
    HistoryEntry,
    MergeBody,
    RequestDetail,
    RequestOut,
    RequestPage,
    RequestPatch,
    StatusBody,
)
from app.requests.visibility import holds, present

S = RequestStatus
MAX_RADIUS_M = 25_000

Coordinator = Annotated[User, Depends(require_roles(*service.COORDINATOR_ROLES))]
Volunteer = Annotated[User, Depends(require_roles(UserRole.VOLUNTEER))]
Responder = Annotated[User, Depends(require_roles(UserRole.VOLUNTEER, *service.COORDINATOR_ROLES))]

router = APIRouter(tags=["requests"])


@router.get("/requests", summary="Search requests")
async def list_requests(
    user: Coordinator,
    session: SessionDep,
    status: Annotated[list[RequestStatus] | None, Query()] = None,
    urgency: Annotated[list[UrgencyLevel] | None, Query()] = None,
    need_type: NeedType | None = None,
    area: Annotated[str | None, Query(max_length=100)] = None,
    bbox: Annotated[str | None, Query(examples=["80.15,12.90,80.28,13.05"])] = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
    q: Annotated[str | None, Query(max_length=100, description="Text search")] = None,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> RequestPage:
    filters = queries.Filters(
        status=status,
        urgency=urgency,
        need_type=need_type,
        area=area,
        bbox=queries.parse_bbox(bbox) if bbox else None,
        since=since,
        until=until,
        text=q,
    )
    found, next_cursor = await queries.list_requests(session, filters, limit=limit, cursor=cursor)
    return RequestPage(items=[present(r, user) for r in found], next_cursor=next_cursor)


@router.get("/requests/nearby", summary="Open requests near a point")
async def nearby(
    user: Volunteer,
    session: SessionDep,
    lat: Annotated[float, Query(ge=-90, le=90)],
    lng: Annotated[float, Query(ge=-180, le=180)],
    radius: Annotated[float, Query(gt=0, description="Metres, at most 25 km")] = 5000,
) -> list[RequestOut]:
    found = await queries.nearby(session, lat, lng, min(radius, MAX_RADIUS_M))
    return [present(r, user, distance_m=round(meters, 1)) for r, meters in found]


@router.get("/review-queue", summary="Requests waiting for a coordinator")
async def review_queue(
    user: Coordinator,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[RequestOut]:
    return [present(r, user) for r in await queries.review_queue(session, limit)]


@router.get("/requests/{request_id}", summary="One request in full")
async def get_request(request_id: uuid.UUID, user: Responder, session: SessionDep) -> RequestDetail:
    request = await service.get(session, request_id)
    coordinator = service.is_coordinator(user)
    visible = (
        coordinator or holds(user, request) or (request.status is S.OPEN and request.is_primary)
    )
    if not visible:
        # "Not found" rather than "forbidden", so ids reveal nothing.
        raise NotFoundError("No such request.")

    detail = RequestDetail(**present(request, user).model_dump())
    if request.claimed_by and (coordinator or request.claimed_by == user.id):
        claimer = await session.get(User, request.claimed_by)
        detail.claimed_by_name = claimer.name if claimer else None
    if coordinator:
        if request.cluster_id:
            members = await queries.cluster_members(session, request.cluster_id)
            detail.cluster = [
                ClusterMember.model_validate(m).model_copy(
                    update={"similarity": None if score is None else round(float(score), 4)}
                )
                for m, score in members
            ]
        detail.history = [
            HistoryEntry(
                action=event.action,
                actor_name=name,
                before=event.before,
                after=event.after,
                created_at=event.created_at,
            )
            for event, name in await audit.history(session, request.id)
        ]
        detail.field_updates = await queries.field_updates(session, request.id)
    return detail


@router.patch("/requests/{request_id}", summary="Correct a request's details")
async def edit_request(
    request_id: uuid.UUID,
    patch: RequestPatch,
    user: Coordinator,
    session: SessionDep,
    resources: ResourcesDep,
) -> RequestOut:
    return present(await service.edit(session, resources.redis, request_id, patch, user), user)


@router.post("/requests/{request_id}/claim", summary="Take a task")
async def claim(
    request_id: uuid.UUID, user: Volunteer, session: SessionDep, resources: ResourcesDep
) -> RequestOut:
    return present(await service.claim(session, resources.redis, request_id, user), user)


@router.post("/requests/{request_id}/approve", summary="Publish a reviewed request")
async def approve(
    request_id: uuid.UUID,
    user: Coordinator,
    session: SessionDep,
    resources: ResourcesDep,
    body: ActionBody | None = None,
) -> RequestOut:
    body = body or ActionBody()
    changed = await service.transition(
        session,
        resources.redis,
        request_id,
        S.OPEN,
        user,
        action="approved",
        only_from={S.NEEDS_REVIEW},
        note=body.note,
        version=body.version,
    )
    return present(changed, user)


@router.post("/requests/{request_id}/reject", summary="Reject as spam or invalid")
async def reject(
    request_id: uuid.UUID,
    user: Coordinator,
    session: SessionDep,
    resources: ResourcesDep,
    body: ActionBody | None = None,
) -> RequestOut:
    body = body or ActionBody()
    changed = await service.transition(
        session,
        resources.redis,
        request_id,
        S.REJECTED,
        user,
        action="rejected",
        note=body.note,
        version=body.version,
    )
    return present(changed, user)


@router.post("/requests/{request_id}/status", summary="Report progress on a task")
async def set_status(
    request_id: uuid.UUID,
    body: StatusBody,
    user: Responder,
    session: SessionDep,
    resources: ResourcesDep,
) -> RequestOut:
    # Claiming, approving, rejecting and merging have routes of their own.
    if body.status not in (S.EN_ROUTE, S.ON_SITE, S.RESOLVED, S.UNREACHABLE, S.OPEN):
        raise InvalidTransitionError(f"{body.status} cannot be set here.")
    changed = await service.transition(
        session,
        resources.redis,
        request_id,
        body.status,
        user,
        action="status_changed",
        only_from={S.CLAIMED, S.EN_ROUTE, S.ON_SITE, S.UNREACHABLE},
        note=body.note,
        version=body.version,
    )
    return present(changed, user)


@router.post("/requests/{request_id}/unclaim", summary="Give a task back")
async def unclaim(
    request_id: uuid.UUID,
    user: Responder,
    session: SessionDep,
    resources: ResourcesDep,
    body: ActionBody | None = None,
) -> RequestOut:
    body = body or ActionBody()
    changed = await service.transition(
        session,
        resources.redis,
        request_id,
        S.OPEN,
        user,
        action="unclaimed",
        only_from={S.CLAIMED, S.EN_ROUTE},
        note=body.note,
        version=body.version,
    )
    return present(changed, user)


@router.post("/requests/{request_id}/assign", summary="Give a task to a volunteer")
async def assign(
    request_id: uuid.UUID,
    body: AssignBody,
    user: Coordinator,
    session: SessionDep,
    resources: ResourcesDep,
) -> RequestOut:
    changed = await service.assign(
        session,
        resources.redis,
        request_id,
        body.volunteer_id,
        user,
        note=body.note,
        version=body.version,
    )
    return present(changed, user)


@router.post("/requests/{request_id}/merge", summary="Merge a duplicate into a cluster's primary")
async def merge(
    request_id: uuid.UUID,
    body: MergeBody,
    user: Coordinator,
    session: SessionDep,
    resources: ResourcesDep,
) -> RequestOut:
    merged = await service.merge(
        session,
        resources.redis,
        request_id,
        body.target_cluster_id,
        user,
        note=body.note,
        version=body.version,
    )
    return present(merged, user)


@router.post("/requests/{request_id}/not-duplicate", summary="Take a request out of its cluster")
async def not_duplicate(
    request_id: uuid.UUID,
    user: Coordinator,
    session: SessionDep,
    resources: ResourcesDep,
    body: ActionBody | None = None,
) -> RequestOut:
    body = body or ActionBody()
    split = await service.split(
        session, resources.redis, request_id, user, note=body.note, version=body.version
    )
    return present(split, user)
