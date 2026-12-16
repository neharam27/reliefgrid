"""Every change to a request goes through here.

Each one is a conditional UPDATE, so two people acting at once cannot both win, plus an
audit entry in the same transaction, then an event after the commit.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi.encoders import jsonable_encoder
from redis.asyncio import Redis
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ai.geocoding.gazetteer import nearest_area
from app.audit import service as audit
from app.db.geo import make_point
from app.db.models import HelpRequest, RequestCluster, RequestStatus, User, UserRole
from app.errors import (
    ClaimConflictError,
    ForbiddenError,
    InvalidTransitionError,
    LocationRequiredError,
    NotFoundError,
    VersionConflictError,
)
from app.metrics import CLAIMS
from app.realtime.pubsub import publish, request_event
from app.requests import state_machine
from app.requests.schemas import RequestOut, RequestPatch
from app.requests.state_machine import HELD, Actor

COORDINATOR_ROLES = (UserRole.COORDINATOR, UserRole.ADMIN)

log = structlog.get_logger(__name__)


def is_coordinator(user: User) -> bool:
    return user.role in COORDINATOR_ROLES


async def get(session: AsyncSession, request_id: uuid.UUID) -> HelpRequest:
    request = await session.get(HelpRequest, request_id, populate_existing=True)
    if request is None:
        raise NotFoundError("No such request.")
    return request


def acting_as(user: User, request: HelpRequest) -> Actor:
    """A volunteer may only act on the request they hold."""
    if is_coordinator(user):
        return Actor.COORDINATOR
    if request.claimed_by != user.id:
        raise ForbiddenError("This request is not assigned to you.")
    return Actor.CLAIMANT


def _conflict(current: HelpRequest) -> VersionConflictError:
    return VersionConflictError(
        "Someone else changed this request. Reload and try again.",
        # Without the phone number: the caller may no longer be entitled to it.
        extra={
            "current": jsonable_encoder(
                RequestOut.model_validate(current), exclude={"contact_phone"}
            )
        },
    )


async def _apply(
    session: AsyncSession, current: HelpRequest, version: int | None, values: dict[str, Any]
) -> HelpRequest:
    """Writes `values` only if the request is still at the version that was checked."""
    expected = current.version if version is None else version
    updated = await session.scalar(
        update(HelpRequest)
        .where(HelpRequest.id == current.id, HelpRequest.version == expected)
        .values(**values, version=HelpRequest.version + 1, updated_at=datetime.now(UTC))
        .returning(HelpRequest.id)
    )
    if updated is None:
        request_id = current.id
        await session.rollback()
        raise _conflict(await get(session, request_id))
    return await get(session, updated)


async def _move(
    session: AsyncSession,
    current: HelpRequest,
    target: RequestStatus,
    *,
    actor: Actor,
    actor_id: uuid.UUID,
    action: str,
    note: str | None = None,
    version: int | None = None,
    assignee: uuid.UUID | None = None,
    extra: dict[str, Any] | None = None,
) -> HelpRequest:
    """One checked status change, with any `extra` columns set in the same write.

    The caller commits.
    """
    state_machine.check(current.status, target, actor)
    publishing = current.status is RequestStatus.NEEDS_REVIEW and target is RequestStatus.OPEN
    if publishing and current.location is None:
        raise LocationRequiredError(
            "Add a map pin before approving: volunteers search by distance."
        )
    before = {"status": current.status, "claimed_by": current.claimed_by}
    now = datetime.now(UTC)
    values: dict[str, Any] = {"status": target} | (extra or {})
    before |= {name: getattr(current, name) for name in extra or {}}
    if target is RequestStatus.CLAIMED:
        values |= {"claimed_by": assignee, "claimed_at": now}
    elif target is RequestStatus.OPEN:
        values |= {"claimed_by": None, "claimed_at": None}
    elif target is RequestStatus.RESOLVED:
        values["resolved_at"] = now

    changed = await _apply(session, current, version, values)
    audit.record(
        session,
        entity_id=changed.id,
        action=action,
        actor_id=actor_id,
        before=before,
        after={"status": changed.status, "claimed_by": changed.claimed_by}
        | {name: getattr(changed, name) for name in extra or {}},
        note=note,
        trace_id=changed.trace_id,
    )
    return changed


async def _finish(
    session: AsyncSession,
    redis: Redis,
    request: HelpRequest,
    event_type: str = "request.updated",
    previous: RequestStatus | None = None,
    holder: uuid.UUID | None = None,
) -> HelpRequest:
    """`holder` is whoever had it before this change, so they hear they lost it."""
    await session.commit()
    await publish(redis, request_event(event_type, request, previous, holder))
    return request


async def transition(
    session: AsyncSession,
    redis: Redis,
    request_id: uuid.UUID,
    target: RequestStatus,
    user: User,
    *,
    action: str,
    only_from: set[RequestStatus] | None = None,
    note: str | None = None,
    version: int | None = None,
) -> HelpRequest:
    current = await get(session, request_id)
    previous, holder = current.status, current.claimed_by
    actor = acting_as(user, current)
    if only_from is not None and previous not in only_from:
        raise InvalidTransitionError(f"This is not possible for a {previous} request.")
    changed = await _move(
        session,
        current,
        target,
        actor=actor,
        actor_id=user.id,
        action=action,
        note=note,
        version=version,
    )
    return await _finish(session, redis, changed, previous=previous, holder=holder)


async def claim(
    session: AsyncSession, redis: Redis, request_id: uuid.UUID, volunteer: User
) -> HelpRequest:
    """Atomic: the database lets exactly one of any number of claimers through.

    Claiming a request you already hold succeeds again, so a retry over a bad network
    is safe.
    """
    volunteer_id = volunteer.id
    now = datetime.now(UTC)
    won = await session.scalar(
        update(HelpRequest)
        .where(
            HelpRequest.id == request_id,
            HelpRequest.status == RequestStatus.OPEN,
            HelpRequest.is_primary,
        )
        .values(
            status=RequestStatus.CLAIMED,
            claimed_by=volunteer_id,
            claimed_at=now,
            version=HelpRequest.version + 1,
            updated_at=now,
        )
        .returning(HelpRequest.id)
    )
    if won is None:
        current = await get(session, request_id)
        if current.claimed_by == volunteer_id and current.status in HELD:
            CLAIMS.labels("repeat").inc()
            return current
        CLAIMS.labels("conflict").inc()
        holder = None
        if current.claimed_by is not None:
            holder = await session.scalar(select(User.name).where(User.id == current.claimed_by))
        raise ClaimConflictError(
            f"Already claimed by {holder}." if holder else "This request is not open.",
            extra={"claimed_by_name": holder, "current_status": current.status.value},
        )

    request = await get(session, won)
    audit.record(
        session,
        entity_id=won,
        action="claimed",
        actor_id=volunteer_id,
        before={"status": RequestStatus.OPEN, "claimed_by": None},
        after={"status": RequestStatus.CLAIMED, "claimed_by": volunteer_id},
        trace_id=request.trace_id,
    )
    CLAIMS.labels("won").inc()
    return await _finish(session, redis, request, "request.claimed", RequestStatus.OPEN)


async def assign(
    session: AsyncSession,
    redis: Redis,
    request_id: uuid.UUID,
    volunteer_id: uuid.UUID,
    coordinator: User,
    *,
    note: str | None = None,
    version: int | None = None,
) -> HelpRequest:
    """Gives a request to a volunteer, taking it off whoever holds it."""
    volunteer = await session.get(User, volunteer_id)
    if volunteer is None or volunteer.role is not UserRole.VOLUNTEER or not volunteer.is_active:
        raise NotFoundError("No active volunteer with that id.")

    current = await get(session, request_id)
    previous, holder = current.status, current.claimed_by
    if current.claimed_by == volunteer_id and current.status in HELD:
        return current

    if current.status in (RequestStatus.CLAIMED, RequestStatus.EN_ROUTE):
        current = await _move(
            session,
            current,
            RequestStatus.OPEN,
            actor=Actor.COORDINATOR,
            actor_id=coordinator.id,
            action="released",
            note=note,
            version=version,
        )
        version = None
    changed = await _move(
        session,
        current,
        RequestStatus.CLAIMED,
        actor=Actor.COORDINATOR,
        actor_id=coordinator.id,
        action="assigned",
        note=note,
        version=version,
        assignee=volunteer_id,
    )
    return await _finish(session, redis, changed, "request.claimed", previous, holder)


_EDITABLE = (
    "urgency",
    "need_types",
    "vulnerable",
    "people_count",
    "water_level",
    "description",
    "summary_en",
    "location_text",
    "area",
    "contact_phone",
)
SET_BY_COORDINATOR = "Set by coordinator"


async def edit(
    session: AsyncSession,
    redis: Redis,
    request_id: uuid.UUID,
    patch: RequestPatch,
    coordinator: User,
) -> HelpRequest:
    current = await get(session, request_id)
    if current.version != patch.version:
        raise _conflict(current)
    if current.status is RequestStatus.MERGED:
        raise InvalidTransitionError("A merged duplicate cannot be edited. Edit the primary.")

    sent = patch.model_dump(exclude_unset=True, exclude={"version"})
    values = {
        name: sent[name]
        for name in _EDITABLE
        if name in sent and sent[name] != getattr(current, name)
    }
    before = {name: getattr(current, name) for name in values}
    after = dict(values)

    if "urgency" in values:
        values["urgency_reasons"] = [*current.urgency_reasons, SET_BY_COORDINATOR]
        after["urgency_reasons"] = values["urgency_reasons"]
        before["urgency_reasons"] = current.urgency_reasons

    pin_moved = (patch.lat, patch.lng) != (current.lat, current.lng)
    if patch.lat is not None and patch.lng is not None and pin_moved:
        values["location"] = make_point(patch.lat, patch.lng)
        values["geocode_confidence"] = 1.0
        values["review_reasons"] = [
            reason
            for reason in current.review_reasons
            if reason not in ("no_location", "low_geocode_confidence")
        ]
        before |= {"lat": current.lat, "lng": current.lng}
        after |= {"lat": patch.lat, "lng": patch.lng}
        if "area" not in sent:
            values["area"] = after["area"] = nearest_area(patch.lat, patch.lng)
            before["area"] = current.area

    if not values:
        return current
    changed = await _apply(session, current, patch.version, values)
    audit.record(
        session,
        entity_id=changed.id,
        action="edited",
        actor_id=coordinator.id,
        before=before,
        after=after,
        trace_id=changed.trace_id,
    )
    return await _finish(session, redis, changed, previous=changed.status)


DEAD_ENDS = (RequestStatus.MERGED, RequestStatus.REJECTED, RequestStatus.RESOLVED)


async def _leave_cluster(session: AsyncSession, cluster_id: uuid.UUID, leaving: uuid.UUID) -> None:
    """One fewer member. A cluster of one is not a cluster, so it is dissolved."""
    cluster = await session.get(RequestCluster, cluster_id, populate_existing=True)
    if cluster is None:
        return
    if cluster.member_count > 2:
        cluster.member_count -= 1
        return
    await session.execute(
        update(HelpRequest)
        .where(HelpRequest.cluster_id == cluster_id, HelpRequest.id != leaving)
        .values(cluster_id=None)
    )
    await session.flush()
    await session.execute(delete(RequestCluster).where(RequestCluster.id == cluster_id))


def _combine(primary: HelpRequest, absorbed: HelpRequest) -> tuple[dict[str, Any], list[str]]:
    """What the primary takes from a duplicate: the larger head count, and everyone vulnerable."""
    values: dict[str, Any] = {}
    notes: list[str] = []
    counts = [c for c in (primary.people_count, absorbed.people_count) if c is not None]
    people = max(counts, default=None)
    if people != primary.people_count:
        values["people_count"] = people
        notes.append(f"people {primary.people_count} to {people} (largest of the reports)")
    union = sorted(set(primary.vulnerable) | set(absorbed.vulnerable))
    if union != sorted(primary.vulnerable):
        values["vulnerable"] = union
        notes.append("vulnerable now " + ", ".join(union))
    return values, notes


async def merge(
    session: AsyncSession,
    redis: Redis,
    request_id: uuid.UUID,
    target_cluster_id: uuid.UUID,
    coordinator: User,
    *,
    note: str | None = None,
    version: int | None = None,
) -> HelpRequest:
    """Folds a duplicate report into the primary of a cluster, and records both sides."""
    current = await get(session, request_id)
    cluster = await session.get(RequestCluster, target_cluster_id, populate_existing=True)
    if cluster is None or cluster.primary_request_id is None:
        raise NotFoundError("No such cluster.")
    if cluster.primary_request_id == current.id:
        raise InvalidTransitionError(
            "This is the primary of that cluster. Merge the others into it."
        )
    primary = await get(session, cluster.primary_request_id)
    if primary.status in DEAD_ENDS:
        raise InvalidTransitionError(f"The primary is {primary.status}, so nothing can join it.")

    previous = current.status
    old_cluster = current.cluster_id
    changed = await _move(
        session,
        current,
        RequestStatus.MERGED,
        actor=Actor.COORDINATOR,
        actor_id=coordinator.id,
        action="merged",
        note=note,
        version=version,
        extra={"is_primary": False, "cluster_id": cluster.id},
    )
    if old_cluster != cluster.id:
        if old_cluster is not None:
            await _leave_cluster(session, old_cluster, changed.id)
        cluster.member_count += 1

    values, notes = _combine(primary, changed)
    primary_before = {name: getattr(primary, name) for name in values}
    if values:
        primary = await _apply(session, primary, None, values)
    audit.record(
        session,
        entity_id=primary.id,
        action="absorbed_duplicate",
        actor_id=coordinator.id,
        before=primary_before,
        after=values,
        note="; ".join([f"Merged report {changed.id}", *notes]),
        trace_id=primary.trace_id,
    )
    await session.commit()
    await publish(redis, request_event("request.updated", changed, previous))
    await publish(redis, request_event("request.updated", primary, primary.status))
    return changed


async def split(
    session: AsyncSession,
    redis: Redis,
    request_id: uuid.UUID,
    coordinator: User,
    *,
    note: str | None = None,
    version: int | None = None,
) -> HelpRequest:
    """ "Not a duplicate": the request stands alone again. Also undoes a merge."""
    current = await get(session, request_id)
    cluster_id = current.cluster_id
    if cluster_id is None:
        raise InvalidTransitionError("This request is not part of a cluster.")
    if current.is_primary:
        raise InvalidTransitionError("The primary is not a duplicate of anything.")

    previous = current.status
    reasons = [r for r in current.review_reasons if r != "possible_duplicate"]
    values: dict[str, Any] = {
        "cluster_id": None,
        "is_primary": True,
        "review_reasons": reasons,
    }
    if previous is RequestStatus.MERGED:
        changed = await _move(
            session,
            current,
            RequestStatus.NEEDS_REVIEW,
            actor=Actor.COORDINATOR,
            actor_id=coordinator.id,
            action="unmerged",
            note=note,
            version=version,
            extra=values,
        )
    else:
        before = {name: getattr(current, name) for name in values}
        changed = await _apply(session, current, version, values)
        audit.record(
            session,
            entity_id=changed.id,
            action="not_duplicate",
            actor_id=coordinator.id,
            before=before,
            after=values,
            note=note,
            trace_id=changed.trace_id,
        )
    await _leave_cluster(session, cluster_id, changed.id)
    await session.commit()
    await publish(redis, request_event("request.updated", changed, previous))
    return changed
