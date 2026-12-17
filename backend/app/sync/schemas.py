import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.db.models import RequestStatus
from app.requests.schemas import RequestOut
from app.text import storable

MAX_BATCH = 100
MAX_KNOWN = 200


class SyncTasks(BaseModel):
    server_time: datetime = Field(description="Send back as `since` next time")
    tasks: list[RequestOut] = Field(description="New or changed since `since`")
    removed: list[uuid.UUID] = Field(
        description="Ids from `known` that are no longer yours to see: drop them"
    )
    location_known: bool = Field(description="False until a location has been sent")


class TaskUpdateIn(BaseModel):
    id: uuid.UUID = Field(description="Made by the client, so that a replay is harmless")
    request_id: uuid.UUID
    new_status: RequestStatus = Field(description="Ignored for a note on its own")
    note_only: bool = Field(
        default=False,
        description="Add the note or photo and leave the status alone, whatever it is by now",
    )
    client_time: AwareDatetime = Field(description="When the volunteer did it")
    note: str | None = Field(default=None, max_length=1000)
    photo_id: uuid.UUID | None = Field(default=None, description="Uploaded beforehand")

    @field_validator("note")
    @classmethod
    def _storable(cls, note: str | None) -> str | None:
        # One unstorable character must not leave the whole batch failing on every retry.
        return None if note is None else storable(note)


class UpdateBatch(BaseModel):
    items: list[TaskUpdateIn] = Field(min_length=1, max_length=MAX_BATCH)


class Outcome(StrEnum):
    APPLIED = "applied"
    DUPLICATE = "duplicate"
    REJECTED = "rejected"


class UpdateResult(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    result: Outcome
    original_result: Outcome | None = Field(
        default=None, description="For a duplicate: what happened the first time"
    )
    reason: str | None = Field(default=None, description="Why it was rejected, to show the person")
    current: RequestOut | None = Field(
        default=None, description="The task as the server has it now, if it exists"
    )


class BatchResult(BaseModel):
    results: list[UpdateResult] = Field(description="In the order they were applied")
