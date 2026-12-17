"""Where volunteers' photos are kept: a folder locally, object storage in the cloud (Phase 8).

A photo lives under the id of the person who sent it, which is how reading it is checked.
Ids are UUIDs, so nothing a client sends can name a path outside the folder.
"""

import uuid
from pathlib import Path

MAX_BYTES = 400_000  # the phone aims for 300 KB
JPEG_START = b"\xff\xd8\xff"


def path_for(directory: str, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> Path:
    return Path(directory) / str(volunteer_id) / f"{photo_id}.jpg"


def save(directory: str, volunteer_id: uuid.UUID, photo_id: uuid.UUID, data: bytes) -> None:
    """A photo is kept as first sent: sending it again changes nothing.

    Written beside the target and then renamed, so a reader never sees half a photo.
    """
    target = path_for(directory, volunteer_id, photo_id)
    if target.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(f".{uuid.uuid4().hex}.part")
    part.write_bytes(data)
    part.replace(target)


def url_for(volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> str:
    return f"/api/v1/uploads/{volunteer_id}/{photo_id}"


def photo_url(directory: str, volunteer_id: uuid.UUID, photo_id: uuid.UUID) -> str | None:
    """The address of a photo this person has uploaded, or None if it never arrived."""
    exists = path_for(directory, volunteer_id, photo_id).is_file()
    return url_for(volunteer_id, photo_id) if exists else None
