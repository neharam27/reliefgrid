from fastapi import APIRouter, Depends

from app.auth.rbac import require_roles
from app.dependencies import SessionDep
from app.requests.service import COORDINATOR_ROLES
from app.stats import service
from app.stats.schemas import StatsOverview

router = APIRouter(
    prefix="/stats", tags=["stats"], dependencies=[Depends(require_roles(*COORDINATOR_ROLES))]
)


@router.get("/overview", summary="Counters and trends for the dashboard")
async def overview(session: SessionDep) -> StatsOverview:
    return await service.overview(session)
