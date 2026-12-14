"""Aggregates for the coordinator dashboard."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.db.models import (
    HelpRequest,
    ProcessingStatus,
    RawMessage,
    ReliefCamp,
    RequestStatus,
    UrgencyLevel,
    User,
    VolunteerProfile,
)
from app.requests.state_machine import HELD
from app.stats.schemas import AreaCount, Bucket, Counters, HourBucket, StatsOverview

_WAITING = (RequestStatus.NEEDS_REVIEW, RequestStatus.OPEN)
_SECONDS_TO_CLAIM = func.extract("epoch", HelpRequest.claimed_at - HelpRequest.created_at)
_CLAIM_BUCKETS = (("< 5 min", 0, 300), ("5-15 min", 300, 900), ("15-30 min", 900, 1800),
                  ("30-60 min", 1800, 3600), ("> 1 h", 3600, None))  # fmt: skip


async def counters(session: AsyncSession) -> Counters:
    status = HelpRequest.status
    row = (
        await session.execute(
            select(
                func.count().filter(status == RequestStatus.NEEDS_REVIEW).label("needs_review"),
                func.count().filter(status == RequestStatus.OPEN).label("open"),
                func.count().filter(status.in_(HELD)).label("in_progress"),
                func.count().filter(status == RequestStatus.RESOLVED).label("resolved"),
                func.count()
                .filter(status.in_(_WAITING), HelpRequest.urgency == UrgencyLevel.CRITICAL)
                .label("critical_waiting"),
                # Unclaimed requests have no value here, and the percentile skips them.
                func.percentile_cont(0.5).within_group(_SECONDS_TO_CLAIM).label("median"),
            )
        )
    ).one()
    state = RawMessage.processing_status
    queue = (
        await session.execute(
            select(
                func.count().filter(
                    state.in_((ProcessingStatus.PENDING, ProcessingStatus.PROCESSING))
                ),
                func.count().filter(state == ProcessingStatus.FAILED),
            ).where(state != ProcessingStatus.PROCESSED)
        )
    ).one()
    return Counters(
        needs_review=row.needs_review,
        open=row.open,
        in_progress=row.in_progress,
        resolved=row.resolved,
        critical_waiting=row.critical_waiting,
        median_time_to_claim_seconds=None if row.median is None else float(row.median),
        queue_depth=queue[0],
        failed_messages=queue[1],
    )


async def _per_hour(
    session: AsyncSession, column: InstrumentedAttribute[datetime | None], since: datetime
) -> dict[datetime, int]:
    hour = func.date_trunc("hour", column, "UTC")
    rows = await session.execute(select(hour, func.count()).where(column >= since).group_by(hour))
    return dict(rows.tuples().all())


async def overview(session: AsyncSession, now: datetime | None = None) -> StatsOverview:
    now = now or datetime.now(UTC)
    first = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    created = await _per_hour(session, HelpRequest.created_at, first)
    claimed = await _per_hour(session, HelpRequest.claimed_at, first)
    resolved = await _per_hour(session, HelpRequest.resolved_at, first)

    statuses = dict(
        (
            await session.execute(
                select(HelpRequest.status, func.count()).group_by(HelpRequest.status)
            )
        )
        .tuples()
        .all()
    )

    in_bucket = [
        func.count().filter(
            and_(low <= _SECONDS_TO_CLAIM, *([] if high is None else [high > _SECONDS_TO_CLAIM]))
        )
        for _, low, high in _CLAIM_BUCKETS
    ]
    claim_counts = (await session.execute(select(*in_bucket))).one()

    waiting = func.count().filter(HelpRequest.status.in_(_WAITING))
    areas = await session.execute(
        select(HelpRequest.area, waiting, func.count())
        .where(HelpRequest.area.is_not(None), HelpRequest.status != RequestStatus.REJECTED)
        .group_by(HelpRequest.area)
        .order_by(waiting.desc(), func.count().desc(), HelpRequest.area)
        .limit(8)
    )

    volunteers = await session.scalar(
        select(func.count())
        .select_from(VolunteerProfile)
        .join(User, User.id == VolunteerProfile.user_id)
        .where(VolunteerProfile.is_available, User.is_active)
    )
    free_beds = await session.scalar(
        select(func.coalesce(func.sum(ReliefCamp.capacity - ReliefCamp.occupancy), 0)).where(
            ReliefCamp.is_open, ReliefCamp.occupancy < ReliefCamp.capacity
        )
    )

    hours = [first + timedelta(hours=n) for n in range(24)]
    return StatsOverview(
        counters=await counters(session),
        by_status=[Bucket(label=s.value, count=statuses.get(s, 0)) for s in RequestStatus],
        hourly=[
            HourBucket(
                hour=h,
                created=created.get(h, 0),
                claimed=claimed.get(h, 0),
                resolved=resolved.get(h, 0),
            )
            for h in hours
        ],
        time_to_claim=[
            Bucket(label=label, count=count)
            for (label, _, _), count in zip(_CLAIM_BUCKETS, claim_counts, strict=True)
        ],
        by_area=[AreaCount(area=a, waiting=w, total=t) for a, w, t in areas],
        volunteers_available=volunteers or 0,
        camp_free_beds=free_beds or 0,
    )
