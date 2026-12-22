"""Photos kept in an S3 bucket, as in the cloud. moto stands in for S3, over real HTTP."""

import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import boto3
import httpx
import pytest
from moto.server import ThreadedMotoServer
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import create_access_token
from app.config import Settings
from app.db.models import UserRole
from app.resources import Resources
from app.uploads.storage import S3Photos
from tests import factories

JPEG = b"\xff\xd8\xff\xe0" + b"1" * 100
BUCKET = "reliefgrid-test-photos"


def _stored(folder: Path) -> list[Path]:
    return list(folder.rglob("*.jpg"))


@pytest.fixture(scope="module")
def s3_endpoint() -> Iterator[str]:
    server = ThreadedMotoServer(port=0, verbose=False)
    server.start()
    _, port = server.get_host_and_port()  # it reports 0.0.0.0, which Windows cannot connect to
    endpoint = f"http://127.0.0.1:{port}"
    boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    ).create_bucket(Bucket=BUCKET)
    yield endpoint
    server.stop()


@pytest.fixture
def cloud_settings(settings: Settings, s3_endpoint: str, tmp_path: Path) -> Settings:
    return settings.model_copy(
        update={
            "upload_dir": str(tmp_path),
            "upload_bucket": BUCKET,
            "s3_endpoint_url": s3_endpoint,
            "aws_access_key_id": "test",
            "aws_secret_access_key": SecretStr("test"),
        }
    )


@pytest.fixture
async def store(cloud_settings: Settings) -> AsyncIterator[S3Photos]:
    photos = S3Photos(cloud_settings)
    yield photos
    await photos.close()


async def test_a_photo_is_kept_as_first_sent(store: S3Photos) -> None:
    volunteer, photo = uuid.uuid4(), uuid.uuid4()
    assert not await store.exists(volunteer, photo)
    assert await store.read(volunteer, photo) is None

    await store.save(volunteer, photo, JPEG)
    await store.save(volunteer, photo, b"\xff\xd8\xff" + b"2" * 50)  # a resend changes nothing
    assert await store.exists(volunteer, photo)
    assert await store.read(volunteer, photo) == JPEG


async def test_a_photo_belongs_to_the_volunteer_who_sent_it(store: S3Photos) -> None:
    volunteer, other, photo = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    await store.save(volunteer, photo, JPEG)
    assert not await store.exists(other, photo)
    assert await store.read(other, photo) is None


def test_the_bucket_must_be_named(settings: Settings) -> None:
    with pytest.raises(ValueError, match="UPLOAD_BUCKET"):
        S3Photos(settings.model_copy(update={"upload_bucket": None}))


@pytest.fixture
def in_the_cloud(app_resources: Resources, cloud_settings: Settings) -> Iterator[Resources]:
    before = app_resources.settings
    app_resources.settings = cloud_settings
    yield app_resources
    app_resources.settings = before


async def test_the_api_stores_and_serves_photos_from_the_bucket(
    client: httpx.AsyncClient,
    db: AsyncSession,
    settings: Settings,
    in_the_cloud: Resources,
    tmp_path: Path,
) -> None:
    volunteer = await factories.make_user(db, UserRole.VOLUNTEER)
    stranger = await factories.make_user(db, UserRole.VOLUNTEER)
    coordinator = await factories.make_user(db, UserRole.COORDINATOR)
    await db.commit()

    def as_user(user: Any) -> dict[str, str]:
        return {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}

    photo = uuid.uuid4()
    put = await client.put(f"/api/v1/uploads/{photo}", content=JPEG, headers=as_user(volunteer))
    assert put.status_code == 200
    url = put.json()["url"]

    for who, status in ((volunteer, 200), (coordinator, 200), (stranger, 404)):
        got = await client.get(url, headers=as_user(who))
        assert got.status_code == status
        if status == 200:
            assert got.content == JPEG and got.headers["content-type"] == "image/jpeg"
    # Nothing was written to the folder: the bucket holds it.
    assert _stored(tmp_path) == []
