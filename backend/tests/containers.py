"""Throwaway Postgres, Redis and ElasticMQ containers for the test run."""

import subprocess
from pathlib import Path

from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.wait_strategies import LogMessageWaitStrategy

REPO_ROOT = Path(__file__).parents[2]
POSTGRES_IMAGE = "reliefgrid-postgres:16"


def postgres_container() -> PostgresContainer:
    """The same image compose uses. The build is cached, so this is quick after the first run."""
    subprocess.run(  # noqa: S603 - fixed arguments
        [  # noqa: S607
            "docker",
            "build",
            "--quiet",
            "--tag",
            POSTGRES_IMAGE,
            str(REPO_ROOT / "infra" / "docker" / "postgres"),
        ],
        check=True,
        capture_output=True,
    )
    postgres = PostgresContainer(POSTGRES_IMAGE, driver="asyncpg")
    # The concurrent claim test holds 100 connections at once.
    return postgres.with_command("postgres -c max_connections=250")


def redis_container() -> RedisContainer:
    return RedisContainer("redis:7-alpine")


def elasticmq_container() -> DockerContainer:
    config = REPO_ROOT / "infra" / "elasticmq" / "elasticmq.conf"
    return (
        DockerContainer("softwaremill/elasticmq-native:1.6.12")
        .with_volume_mapping(str(config), "/opt/elasticmq.conf", "ro")
        .with_exposed_ports(9324)
        .waiting_for(LogMessageWaitStrategy("ElasticMQ server .* started"))
    )
