"""What a volunteer's phone keeps, and what it did while it had no signal.

The phone may send the same batch any number of times. Each item carries an id the phone made,
which is the primary key of `task_updates`: the first delivery decides, later ones are told so.
Every item is judged against the task as it is now, not as the phone last saw it.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.db.models import HelpRequest, RequestStatus, TaskUpdate, User, VolunteerProfile
from app.errors import ForbiddenError, InvalidTransitionError, VersionConflictError
from app.realtime.pubsub import publish, request_event
from app.requests import queries, state_machine
from app.requests.service import get, move
from app.requests.state_machine import HELD, Actor
from app.requests.visibility import VOLUNTEER_RADIUS_M, present
from app.sync.schemas import Outcome, SyncTasks, TaskUpdateIn, UpdateResult
from app.uploads.storage import PhotoStore, url_for

S = RequestStatus
# Finished tasks stay on the phone this long, so the volunteer can see what they did.
RECENT = timedelta(days=7)
# Allows for a change that was being committed while the last answer was built.
OVERLAP = timedelta(seconds=5)
# What a phone may set. Claiming needs a connection: two people must not both think they won.
SETTABLE = (S.EN_ROUTE, S.ON_SITE, S.RESOLVED, S.UNREACHABLE, S.OPEN)
_ATTEMPTS = 3


async def _visible(session: AsyncSession, volunteer: User) -> tuple[list[HelpRequest], bool]:
    """The volunteer's own tasks and the open ones around them."""
    mine = list(
        await session.scalars(
            select(HelpRequest)
            .where(
                HelpRequest.claimed_by == volunteer.id,
                or_(
                    HelpRequest.status.in_(HELD),
                    HelpRequest.updated_at > datetime.now(UTC) - RECENT,
                ),
            )
            .execution_options(populate_existing=True)
        )
    )
    profile = await session.get(VolunteerProfile, volunteer.id, populate_existing=True)
    if profile is None or profile.last_location is None:
        return mine, False
    lat, lng = await queries.volunteer_point(session, volunteer.id)
    nearby = await queries.nearby(session, lat, lng, VOLUNTEER_RADIUS_M)
    held = {request.id for request in mine}
    return mine + [request for request, _ in nearby if request.id not in held], True


async def tasks(
    session: AsyncSession, volunteer: User, since: datetime | None, known: list[uuid.UUID]
) -> SyncTasks:
    now = datetime.now(UTC)
    visible, location_known = await _visible(session, volunteer)
    ids = {request.id for request in visible}
    have = set(known)
    changed = [
        request
        for request in visible
        # Not only what changed: walking towards a task brings it into view without changing it.
        if since is None or request.id not in have or request.updated_at > since - OVERLAP
    ]
    return SyncTasks(
        server_time=now,
        tasks=[present(request, volunteer) for request in changed],
        removed=[id_ for id_ in known if id_ not in ids],
        location_known=location_known,
    )


async def _why_not_yours(session: AsyncSession, request: HelpRequest) -> str:
    if request.claimed_by is not None:
        name = await session.scalar(select(User.name).where(User.id == request.claimed_by))
        return f"This task was reassigned to {name}."
    if request.status is S.MERGED:
        return "This task was merged into another report."
    if request.status is S.REJECTED:
        return "A coordinator closed this task."
    return "This task was released and you no longer hold it."


async def _apply_one(
    session: AsyncSession,
    redis: Redis,
    photos: PhotoStore,
    volunteer_id: uuid.UUID,
    item: TaskUpdateIn,
) -> UpdateResult:
    def answer(result: Outcome, current: HelpRequest | None, **more: Any) -> UpdateResult:
        return UpdateResult(
            id=item.id,
            request_id=item.request_id,
            result=result,
            current=None if current is None else present(current, volunteer),
            **more,
        )

    for _ in range(_ATTEMPTS):
        # Read again each time round: a lost race rolls the session back and expires it.
        volunteer = await session.get_one(User, volunteer_id, populate_existing=True)
        current = await session.get(HelpRequest, item.request_id, populate_existing=True)
        if current is None:
            return answer(Outcome.REJECTED, None, reason="There is no such task.")

        url = None
        if item.photo_id and await photos.exists(volunteer_id, item.photo_id):
            url = url_for(volunteer_id, item.photo_id)
        first = await session.scalar(
            insert(TaskUpdate)
            .values(
                id=item.id,
                request_id=item.request_id,
                volunteer_id=volunteer_id,
                # A note says nothing about the status, so it is filed under the current one.
                new_status=current.status if item.note_only else item.new_status,
                note=item.note,
                photo_url=url,
                client_time=item.client_time,
            )
            .on_conflict_do_nothing(index_elements=[TaskUpdate.id])
            .returning(TaskUpdate.id)
        )
        if first is None:
            earlier = await session.get_one(TaskUpdate, item.id, populate_existing=True)
            if earlier.volunteer_id != volunteer_id or earlier.request_id != item.request_id:
                return answer(Outcome.REJECTED, None, reason="That update id is already taken.")
            return answer(
                Outcome.DUPLICATE, current, original_result=Outcome(earlier.result or "rejected")
            )

        previous, holder = current.status, current.claimed_by
        reason = None
        changed = current
        if current.claimed_by != volunteer_id:
            reason = await _why_not_yours(session, current)
        elif not item.note_only and item.new_status is not current.status:
            try:
                if item.new_status not in SETTABLE:
                    raise InvalidTransitionError("That cannot be set from a phone.")
                state_machine.check(current.status, item.new_status, Actor.CLAIMANT)
                changed = await move(
                    session,
                    current,
                    item.new_status,
                    actor=Actor.CLAIMANT,
                    actor_id=volunteer_id,
                    action="status_changed",
                    note=item.note,
                )
            except VersionConflictError:
                continue  # somebody changed it between the read and the write: judge it again
            except (InvalidTransitionError, ForbiddenError):
                reason = f"This task is already {current.status.value.replace('_', ' ')}."

        if reason is None:
            # A note or photo on its own, or a photo that came with the status change.
            moved = changed.status is not previous
            if url or (item.note and not moved):
                audit.record(
                    session,
                    entity_id=item.request_id,
                    action="field_note",
                    actor_id=volunteer_id,
                    after={"photo_url": url} if url else None,
                    note=None if moved else item.note,
                    trace_id=changed.trace_id,
                )

        outcome = Outcome.APPLIED if reason is None else Outcome.REJECTED
        record = await session.get_one(TaskUpdate, item.id)
        record.result = outcome.value
        response = answer(outcome, changed, reason=reason)
        await session.commit()
        if outcome is Outcome.APPLIED:
            await publish(redis, request_event("request.updated", changed, previous, holder))
        return response

    current = await get(session, item.request_id)
    volunteer = await session.get_one(User, volunteer_id, populate_existing=True)
    return answer(Outcome.REJECTED, current, reason="The task kept changing. Try again.")


async def apply_updates(
    session: AsyncSession,
    redis: Redis,
    photos: PhotoStore,
    volunteer: User,
    items: list[TaskUpdateIn],
) -> list[UpdateResult]:
    """In the order the volunteer did them, each in its own transaction."""
    volunteer_id = volunteer.id
    return [
        await _apply_one(session, redis, photos, volunteer_id, item)
        for item in sorted(items, key=lambda item: item.client_time)
    ]
