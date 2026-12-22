"""Application factory: `uvicorn --factory app.main:create_app`."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app import health
from app.admin import routes as admin_user_routes
from app.auth import routes as auth_routes
from app.camps import routes as camp_routes
from app.config import Settings, get_settings
from app.demo import routes as demo_routes
from app.demo.replay import routes as replay_routes
from app.errors import register_error_handlers
from app.intake import admin_routes
from app.intake import routes as intake_routes
from app.logging import RequestContextMiddleware, configure_logging
from app.public import routes as public_routes
from app.realtime import ws
from app.realtime.ws import Hub
from app.requests import routes as request_routes
from app.resources import Resources
from app.stats import routes as stats_routes
from app.sync import routes as sync_routes
from app.uploads import routes as upload_routes
from app.volunteers import me as volunteer_me
from app.volunteers import routes as volunteer_routes

API_PREFIX = "/api/v1"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    for replay in app.state.replays:
        replay.cancel()
    await asyncio.gather(*app.state.replays, return_exceptions=True)
    await app.state.hub.stop()
    await app.state.resources.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="ReliefGrid API",
        version="0.1.0",
        description="Flood-response coordination for Chennai.",
        lifespan=_lifespan,
    )
    app.state.resources = Resources.create(settings)
    app.state.hub = Hub(app.state.resources)
    app.state.replays = set()
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(auth_routes.router)
    api.include_router(intake_routes.router)
    api.include_router(request_routes.router)
    api.include_router(admin_routes.router)
    api.include_router(admin_user_routes.router)
    api.include_router(camp_routes.router)
    api.include_router(volunteer_routes.router)
    api.include_router(volunteer_me.router)
    api.include_router(sync_routes.router)
    api.include_router(upload_routes.router)
    api.include_router(stats_routes.router)
    api.include_router(public_routes.router)
    api.include_router(demo_routes.router)
    if settings.demo_mode:
        api.include_router(replay_routes.router)
    api.include_router(ws.router)
    app.include_router(health.router)
    app.include_router(api)
    return app
