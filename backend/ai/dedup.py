"""Finding reports of the same incident, and grouping them.

A new report matches an existing one when they are close in space, recent, and say similar
things. Similarity is cosine over the embeddings of "summary | place". The first report of an
incident stays primary: volunteers see one task, coordinators see how many people reported it.

How alike two reports must be depends on how well their place is known. Two map pins within 500 m
are strong evidence of one spot. A neighbourhood name is not: every report that names Velachery
sits at the same point, so many different households look "near" each other, and only the words
can tell them apart. Unless both reports are pinned (or one caller sent both), they must therefore
be more alike (`dedup_area_similarity`).
"""

import uuid
from dataclasses import dataclass

from geoalchemy2 import Geography
from sqlalchemy import and_, cast, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.geo import make_point
from app.db.models import HelpRequest, RequestCluster, RequestStatus

# A report that is finished, thrown out or already folded into another cannot gain duplicates.
EXCLUDED = (RequestStatus.RESOLVED, RequestStatus.REJECTED, RequestStatus.MERGED)

# Where a location came from, for the reports whose place is certain to within a few metres.
PRECISE_SOURCES = ("pin",)

# The advisory lock held while requests are matched and grouped. Any number, as long as every
# process that does either uses the same one.
DEDUP_LOCK = 7_341_001


@dataclass(frozen=True)
class Match:
    request_id: uuid.UUID
    cluster_id: uuid.UUID | None
    similarity: float


async def find_match(
    session: AsyncSession,
    *,
    embedding: list[float],
    lat: float | None,
    lng: float | None,
    phone: str | None,
    pinned: bool,
    threshold: float,
    area_threshold: float,
    radius_m: int,
    window_hours: int,
) -> Match | None:
    """The most similar recent report nearby, or the same caller's, if similar enough.

    `threshold` applies between two pinned reports and to one caller's own repeats;
    `area_threshold` (the stricter one) applies when either report only names a neighbourhood.
    """
    distance = HelpRequest.embedding.cosine_distance(embedding)
    query = select(HelpRequest.id, HelpRequest.cluster_id, (1 - distance).label("similarity"))
    query = query.where(
        HelpRequest.embedding.is_not(None),
        HelpRequest.is_spam.is_(False),
        HelpRequest.status.not_in(EXCLUDED),
        HelpRequest.created_at > func.now() - func.make_interval(0, 0, 0, 0, window_hours),
    )
    close_enough = distance <= 1 - threshold
    if lat is not None and lng is not None:
        point = cast(make_point(lat, lng), Geography)
        query = query.where(func.ST_DWithin(HelpRequest.location, point, radius_m))
        sure_of_place = (
            and_(HelpRequest.geocode_source.in_(PRECISE_SOURCES), close_enough) if pinned else None
        )
        same_caller = and_(HelpRequest.contact_phone == phone, close_enough) if phone else None
        alike = [distance <= 1 - area_threshold, sure_of_place, same_caller]
        query = query.where(or_(*(c for c in alike if c is not None)))
    elif phone:
        # Without a place, only the same caller can be the same incident.
        query = query.where(HelpRequest.contact_phone == phone, close_enough)
    else:
        return None
    row = (await session.execute(query.order_by(distance).limit(1))).first()
    if row is None:
        return None
    return Match(row.id, row.cluster_id, float(row.similarity))


async def join_cluster(session: AsyncSession, match: Match) -> uuid.UUID:
    """Adds one more member to the match's cluster, creating it with the match as primary."""
    if match.cluster_id is not None:
        await session.execute(
            update(RequestCluster)
            .where(RequestCluster.id == match.cluster_id)
            .values(member_count=RequestCluster.member_count + 1)
        )
        return match.cluster_id
    cluster = RequestCluster(primary_request_id=match.request_id, member_count=2)
    session.add(cluster)
    await session.flush()
    await session.execute(
        update(HelpRequest).where(HelpRequest.id == match.request_id).values(cluster_id=cluster.id)
    )
    return cluster.id
