"""Read-only searches over requests."""

import base64
import uuid
from dataclasses import dataclass
from datetime import datetime

from geoalchemy2 import Geography, Geometry
from sqlalchemy import Text, cast, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import ARRAY, array
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.geo import SRID, make_point
from app.db.models import (
    HelpRequest,
    RequestStatus,
    TaskUpdate,
    UrgencyLevel,
    User,
    VolunteerProfile,
)
from app.errors import AppError
from app.requests.schemas import FieldUpdate


@dataclass(frozen=True)
class Filters:
    status: list[RequestStatus] | None = None
    urgency: list[UrgencyLevel] | None = None
    need_type: str | None = None
    area: str | None = None
    bbox: tuple[float, float, float, float] | None = None  # min_lng, min_lat, max_lng, max_lat
    since: datetime | None = None
    until: datetime | None = None
    text: str | None = None


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    try:
        west, south, east, north = (float(part) for part in value.split(","))
    except ValueError:
        raise AppError("bbox must be min_lng,min_lat,max_lng,max_lat.") from None
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise AppError("bbox must be min_lng,min_lat,max_lng,max_lat.")
    return west, south, east, north


def _encode_cursor(request: HelpRequest) -> str:
    raw = f"{request.created_at.isoformat()}|{request.id}"
    return base64.urlsafe_b64encode(raw.encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        created_at, request_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(created_at), uuid.UUID(request_id)
    except ValueError:
        raise AppError("Invalid cursor.") from None


async def list_requests(
    session: AsyncSession, filters: Filters, *, limit: int, cursor: str | None = None
) -> tuple[list[HelpRequest], str | None]:
    """Newest first, paged by position rather than offset, so new arrivals shift nothing."""
    query = select(HelpRequest)
    if filters.status:
        query = query.where(HelpRequest.status.in_(filters.status))
    if filters.urgency:
        query = query.where(HelpRequest.urgency.in_(filters.urgency))
    if filters.need_type:
        wanted = cast(array([filters.need_type]), ARRAY(Text))
        query = query.where(HelpRequest.need_types.bool_op("@>")(wanted))
    if filters.area:
        query = query.where(func.lower(HelpRequest.area) == filters.area.lower())
    if filters.bbox:
        envelope = cast(func.ST_MakeEnvelope(*filters.bbox, SRID), Geography)
        query = query.where(func.ST_Intersects(HelpRequest.location, envelope))
    if filters.since:
        query = query.where(HelpRequest.created_at >= filters.since)
    if filters.until:
        query = query.where(HelpRequest.created_at < filters.until)
    if filters.text:
        searched = (HelpRequest.description, HelpRequest.summary_en, HelpRequest.location_text)
        query = query.where(
            or_(*[column.icontains(filters.text, autoescape=True) for column in searched])
        )
    if cursor:
        query = query.where(
            tuple_(HelpRequest.created_at, HelpRequest.id) < tuple_(*_decode_cursor(cursor))
        )
    query = query.order_by(HelpRequest.created_at.desc(), HelpRequest.id.desc()).limit(limit + 1)

    found = list(await session.scalars(query))
    more = len(found) > limit
    found = found[:limit]
    return found, _encode_cursor(found[-1]) if more else None


async def volunteer_point(session: AsyncSession, user_id: uuid.UUID) -> tuple[float, float]:
    """Where a volunteer last said they were. Only for one who has said."""
    point = cast(VolunteerProfile.last_location, Geometry)
    lat, lng = (
        await session.execute(
            select(func.ST_Y(point), func.ST_X(point)).where(VolunteerProfile.user_id == user_id)
        )
    ).one()
    return lat, lng


async def field_updates(session: AsyncSession, request_id: uuid.UUID) -> list[FieldUpdate]:
    """What volunteers reported from this task, in the order they did it."""
    rows = await session.execute(
        select(TaskUpdate, User.name)
        .join(User, User.id == TaskUpdate.volunteer_id)
        .where(TaskUpdate.request_id == request_id)
        .order_by(TaskUpdate.client_time, TaskUpdate.received_at)
    )
    return [
        FieldUpdate(
            id=update.id,
            volunteer_name=name,
            new_status=update.new_status,
            note=update.note,
            photo_url=update.photo_url,
            client_time=update.client_time,
            received_at=update.received_at,
            result=update.result or "rejected",
        )
        for update, name in rows
    ]


async def nearby(
    session: AsyncSession, lat: float, lng: float, radius_m: float, limit: int = 50
) -> list[tuple[HelpRequest, float]]:
    """Open requests around a point: most urgent first, then closest."""
    point = cast(make_point(lat, lng), Geography)
    distance = func.ST_Distance(HelpRequest.location, point)
    rows = await session.execute(
        select(HelpRequest, distance)
        .where(
            HelpRequest.status == RequestStatus.OPEN,
            HelpRequest.is_primary,
            func.ST_DWithin(HelpRequest.location, point, radius_m),
        )
        .order_by(HelpRequest.urgency.desc(), distance)
        .limit(limit)
    )
    return [(request, meters) for request, meters in rows]


async def review_queue(session: AsyncSession, limit: int) -> list[HelpRequest]:
    """Waiting for a person: most urgent first, then longest waiting."""
    return list(
        await session.scalars(
            select(HelpRequest)
            .where(HelpRequest.status == RequestStatus.NEEDS_REVIEW)
            .order_by(HelpRequest.urgency.desc(), HelpRequest.created_at)
            .limit(limit)
        )
    )


async def cluster_members(
    session: AsyncSession, cluster_id: uuid.UUID
) -> list[tuple[HelpRequest, float | None]]:
    """Members, the primary first, each with how alike its summary is to the primary's."""
    members = list(
        await session.scalars(
            select(HelpRequest)
            .where(HelpRequest.cluster_id == cluster_id)
            .order_by(HelpRequest.is_primary.desc(), HelpRequest.created_at)
            .execution_options(populate_existing=True)
        )
    )
    primary = next((m for m in members if m.is_primary), None)
    if primary is None or primary.embedding is None:
        return [(m, None) for m in members]
    similarity = {
        row.id: row.similarity
        for row in await session.execute(
            select(
                HelpRequest.id,
                (1 - HelpRequest.embedding.cosine_distance(primary.embedding)).label("similarity"),
            ).where(HelpRequest.cluster_id == cluster_id, HelpRequest.embedding.is_not(None))
        )
    }
    return [(m, similarity.get(m.id)) for m in members]
