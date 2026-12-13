"""Application settings, read from the environment and an optional .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_MARKER = "change-me"
_MIN_SECRET_LENGTH = 32
# Anchored to this file, so the working directory never decides which .env is read.
_BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_BACKEND_DIR.parent / ".env", _BACKEND_DIR / ".env"), extra="ignore"
    )

    environment: Literal["local", "test", "dev", "prod"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    demo_mode: bool = False
    demo_password: SecretStr = SecretStr("demo-password")

    database_url: str = "postgresql+asyncpg://reliefgrid:reliefgrid@localhost:5433/reliefgrid"
    redis_url: str = "redis://localhost:6380/0"

    # None means real AWS SQS.
    queue_endpoint_url: str | None = "http://localhost:9324"
    queue_name: str = "intake"
    dlq_name: str = "intake-dlq"
    aws_region: str = "us-east-1"
    aws_access_key_id: str | None = None
    aws_secret_access_key: SecretStr | None = None

    jwt_secret: SecretStr = SecretStr("local-dev-jwt-secret-change-me-0000000000")
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7
    bcrypt_rounds: int = 12
    cookie_secure: bool = False
    webhook_secret: SecretStr = SecretStr("local-dev-webhook-secret-change-me")

    llm_provider: Literal["fake", "anthropic", "openai"] = "fake"
    llm_model: str = "claude-haiku-5-5"

    @model_validator(mode="after")
    def _refuse_placeholder_secrets_when_deployed(self) -> Self:
        if self.environment in ("local", "test"):
            return self
        for name in ("jwt_secret", "webhook_secret"):
            value: str = getattr(self, name).get_secret_value()
            if _PLACEHOLDER_MARKER in value or len(value) < _MIN_SECRET_LENGTH:
                raise ValueError(f"{name.upper()} must be a real secret outside local/test")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
