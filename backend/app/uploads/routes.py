"""Photos from the field. Sent once, before the update that mentions them."""

import asyncio
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import ratelimit
from app.dependencies import ResourcesDep
from app.errors import AppError, NotFoundError, PayloadTooLargeError
from app.requests.routes import Responder, Volunteer
from app.requests.service import is_coordinator
from app.uploads import storage

router = APIRouter(prefix="/uploads", tags=["uploads"])


class Uploaded(BaseModel):
    url: str


async def _read_limited(request: Request) -> bytes:
    """Stops at the limit instead of holding whatever is sent."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > storage.MAX_BYTES:
            raise PayloadTooLargeError("The photo is too large.")
    return bytes(body)


@router.put(
    "/{photo_id}",
    summary="Store a JPEG photo",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"image/jpeg": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload(
    photo_id: uuid.UUID, request: Request, user: Volunteer, resources: ResourcesDep
) -> Uploaded:
    settings = resources.settings
    await ratelimit.enforce(
        resources.redis, f"upload:{user.id}", settings.rate_limit_upload_per_minute
    )
    data = await _read_limited(request)
    if not data.startswith(storage.JPEG_START):
        raise AppError("Only JPEG photos are accepted.")
    await asyncio.to_thread(storage.save, settings.upload_dir, user.id, photo_id, data)
    return Uploaded(url=storage.url_for(user.id, photo_id))


@router.get("/{volunteer_id}/{photo_id}", summary="A photo", response_class=FileResponse)
async def photo(
    volunteer_id: uuid.UUID, photo_id: uuid.UUID, user: Responder, resources: ResourcesDep
) -> FileResponse:
    path = storage.path_for(resources.settings.upload_dir, volunteer_id, photo_id)
    # Coordinators see every photo, a volunteer their own. Otherwise it "does not exist".
    if not (is_coordinator(user) or user.id == volunteer_id) or not path.is_file():
        raise NotFoundError("No such photo.")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )
